import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import Job
from app.db.session import identity_session
from tests.helpers import events

SETTINGS = "/api/organisation/settings"
SETUP = {"timezone": "Asia/Kolkata", "security_emails": ["Security@Example.com"]}


async def admin_client(org, client_for):
    return client_for(await org.member("admin", all_departments=True))


async def queued(job_type: str) -> int:
    async with identity_session() as db:
        return len((await db.scalars(select(Job).where(Job.type == job_type))).all())


async def test_defaults_match_the_design(make_org, client_for):
    org = await make_org(ready=False)
    client = await admin_client(org, client_for)
    values = (await client.get(SETTINGS)).json()
    expected = {
        "ai_mode": None,
        "free_provider": "gemini",
        "ocr_provider": "tesseract",
        "safety_check": False,
        "malware_scan": False,
        "chat_history": False,
        "google_login": False,
        "citations": True,
        "mfa_policy": "admins",
        "redaction": ["email", "national_id", "phone", "bank"],
        "redact_before_openai": True,
        "log_retention_days": 365,
        "chat_retention_days": 365,
        "role_access_levels": {"viewer": 1, "analyst": 2, "admin": 3},
        "chat_rate_per_minute": 10,
        "lockout_attempts": 5,
        "lockout_minutes": 15,
        "spend_mode": "department",
        "daily_limit_usd": 1,
        "monthly_cap_usd": 5,
        "incident_roles": ["analyst", "admin"],
        "security_emails": [],
        "timezone": None,
        "languages": ["en"],
        "default_language": "en",
        "ai_ready": False,
        "missing_setup": ["ai_mode", "timezone", "security_emails"],
        "lm_studio_available": False,
    }
    assert values == expected


async def test_ai_stays_off_until_setup_is_complete(make_org, client_for):
    org = await make_org(ready=False)
    client = await admin_client(org, client_for)
    assert (await client.patch(SETTINGS, json=SETUP)).json()["missing_setup"] == ["ai_mode"]
    me = (await client.get("/api/auth/me")).json()
    assert (me["ai_ready"], me["tenant_status"]) == (False, "setup")
    assert (await client.patch(SETTINGS, json={"ai_mode": "paid"})).status_code == 400
    done = await client.patch(SETTINGS, json={"ai_mode": "paid", "confirm_ai_mode": True})
    assert done.json()["ai_ready"] is True and done.json()["security_emails"] == ["security@example.com"]
    me = (await client.get("/api/auth/me")).json()
    assert (me["ai_ready"], me["tenant_status"]) == (True, "active")
    assert await queued("reindex") == 0


async def test_changing_provider_needs_confirmation_warning_and_reindex(org, client_for):
    client = await admin_client(org, client_for)
    free = {"ai_mode": "free"}
    assert (await client.patch(SETTINGS, json=free)).status_code == 400
    warning = await client.patch(SETTINGS, json=free | {"confirm_ai_mode": True})
    assert warning.status_code == 400 and "Gemini" in warning.json()["detail"]
    both = {"confirm_ai_mode": True, "accept_gemini_warning": True}
    assert (await client.patch(SETTINGS, json=free | both)).status_code == 200
    assert await queued("reindex") == 1


@pytest.mark.parametrize(
    "body",
    [
        {"ocr_provider": "openai"},
        {"default_language": "ta"},
        {"timezone": "Mars/Base"},
        {"free_provider": "lm_studio"},
        {"languages": []},
        {"security_emails": []},
        {"role_access_levels": {"viewer": 1}},
        {"role_access_levels": {"viewer": 4, "analyst": 2, "admin": 3}},
        {"monthly_cap_usd": -1},
        {"log_retention_days": 0},
        {"ai_mode": None},
        {"malware_scan": True},
        {"unknown": 1},
        {"ai_mode": "free", "ocr_provider": "azure", "confirm_ai_mode": True, "accept_gemini_warning": True},
    ],
)
async def test_invalid_settings_are_refused(org, client_for, body):
    client = await admin_client(org, client_for)
    before = (await client.get(SETTINGS)).json()
    assert (await client.patch(SETTINGS, json=body)).status_code == 400
    assert (await client.get(SETTINGS)).json() == before


async def test_openai_ocr_and_redaction_exclude_each_other(org, client_for):
    client = await admin_client(org, client_for)
    together = {"ocr_provider": "openai", "redact_before_openai": False}
    assert (await client.patch(SETTINGS, json=together)).status_code == 200
    assert (await client.patch(SETTINGS, json={"redact_before_openai": True})).status_code == 400


@pytest.mark.parametrize("existing,jobs", [(True, 1), (False, 0)])
async def test_malware_toggle_asks_about_existing_files(org, client_for, existing, jobs):
    client = await admin_client(org, client_for)
    body = {"malware_scan": True, "scan_existing_files": existing}
    assert (await client.patch(SETTINGS, json=body)).status_code == 200
    assert await queued("rescan") == jobs


async def test_lm_studio_only_in_development(org, client_for, monkeypatch):
    monkeypatch.setattr(get_settings(), "app_env", "development")
    client = await admin_client(org, client_for)
    body = {"ai_mode": "free", "free_provider": "lm_studio", "confirm_ai_mode": True}
    assert (await client.patch(SETTINGS, json=body)).status_code == 200


async def test_setting_changes_are_logged_without_personal_data(org, client_for):
    client = await admin_client(org, client_for)
    await client.patch(SETTINGS, json={"monthly_cap_usd": 9.5, "security_emails": ["boss@example.com"]})
    entry = (await events(org, "SETTINGS_CHANGED"))[0]
    assert entry.details["changes"]["monthly_cap_usd"] == {"from": 5.0, "to": 9.5}
    assert "boss@example.com" not in str(entry.details) and entry.department_ids == []


async def test_language_choice(org, client_for):
    await org.set(languages=["en", "ta"])
    client = client_for(await org.member())
    assert (await client.patch("/api/auth/me", json={"language": "ta"})).json()["language"] == "ta"
    assert (await client.patch("/api/auth/me", json={"language": "hi"})).status_code == 400
    await org.set(languages=["en"])
    assert (await client.get("/api/auth/me")).json()["language"] == "en"


async def test_departments_and_categories(org, client_for):
    client = await admin_client(org, client_for)
    legal = await client.post("/api/organisation/departments", json={"name": " Legal "})
    assert legal.status_code == 201 and legal.json()["name"] == "Legal"
    assert (await client.post("/api/organisation/departments", json={"name": "Legal"})).status_code == 409
    path = f"/api/organisation/departments/{legal.json()['id']}"
    assert (await client.patch(path, json={"name": "HR"})).status_code == 409
    assert (await client.patch(path, json={"name": "Law"})).json()["name"] == "Law"
    assert (await client.delete(path)).status_code == 204
    await org.member("viewer", ("HR",))
    used = f"/api/organisation/departments/{org.departments['HR'].id}"
    assert (await client.delete(used)).status_code == 409
    travel = await client.post("/api/organisation/categories", json={"name": "Travel"})
    assert travel.json()["playbook"] == "general_policy"
    path = f"/api/organisation/categories/{travel.json()['id']}"
    assert (await client.patch(path, json={"playbook": "hr_policy"})).json()["playbook"] == "hr_policy"
    assert (await client.patch(path, json={"playbook": "made_up"})).status_code == 400
    assert (await client.delete(path)).status_code == 204


async def test_approved_contacts(org, client_for):
    client = await admin_client(org, client_for)
    path = "/api/organisation/approved-contacts"
    email = await client.post(path, json={"type": "email", "value": "HR-Help@Example.com", "label": "HR"})
    assert email.json()["value"] == "hr-help@example.com"
    phone = await client.post(path, json={"type": "phone", "value": "+91 (44) 2222-3333"})
    assert phone.json()["value"] == "+914422223333"
    for bad in ({"type": "email", "value": "nope"}, {"type": "phone", "value": "call me"}):
        assert (await client.post(path, json=bad)).status_code == 400
    again = await client.post(path, json={"type": "email", "value": "hr-help@example.com"})
    assert again.status_code == 409
    assert (await client.delete(f"{path}/{email.json()['id']}")).status_code == 204
    assert [c["type"] for c in (await client.get(path)).json()] == ["phone"]
    assert len(await events(org, "APPROVED_CONTACT_ADDED")) == 2
    assert len(await events(org, "APPROVED_CONTACT_REMOVED")) == 1


async def test_primary_department_rules(org, client_for):
    client = await admin_client(org, client_for)
    person = await org.member()
    path = f"/api/organisation/users/{person.user.id}/grants"
    hr, it = str(org.departments["HR"].id), str(org.departments["IT"].id)
    for body in (
        {"department_ids": [hr, it]},
        {"department_ids": [hr], "primary_department_id": it},
    ):
        assert (await client.put(path, json=body)).status_code == 400
    body = {"all_departments": True, "department_ids": [], "primary_department_id": it}
    assert (await client.put(path, json=body)).json()["primary_department_id"] == it
