import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from app.db.models import Job, SecurityIncident, utcnow
from app.db.session import system_session
from app.services import incidents
from app.worker.loop import drain
from tests.helpers import events


async def draft(member, session_for, summary="Laptop stolen, call bob@example.com", severity="HIGH"):
    async with session_for(member) as db:
        result = await incidents.create_draft(db, member.auth, summary, severity)
        await db.commit()
    return result


async def test_nothing_is_reported_before_confirm(org, client_for, session_for, outbox):
    analyst = await org.member("analyst", ("IT",))
    made = await draft(analyst, session_for)
    assert set(made) == {"id", "summary", "severity", "expires_at"}
    await drain()
    assert outbox == [] and await events(org, "INCIDENT_CONFIRMED") == []
    admin = client_for(await org.member("admin", all_departments=True))
    assert (await admin.get("/api/incidents")).json() == []


async def test_confirm_sends_one_email_however_often_it_is_pressed(org, client_for, session_for, outbox):
    analyst = await org.member("analyst", ("IT",))
    made = await draft(analyst, session_for)
    client = client_for(analyst)
    path = f"/api/incidents/{made['id']}/confirm"
    answers = await asyncio.gather(*(client.post(path) for _ in range(4)))
    assert {a.status_code for a in answers} == {200}
    assert {a.json()["status"] for a in answers} == {"open"}
    await drain()
    await client.post(path)
    await drain()
    assert len(outbox) == 1 and outbox[0]["to"] == ["security@example.com"]
    assert "Laptop stolen" in outbox[0]["body"] and "bob@example.com" not in outbox[0]["body"]
    assert len(await events(org, "INCIDENT_CONFIRMED")) == 1
    listed = (await client.get("/api/incidents")).json()
    assert listed[0]["email_status"] == "sent" and listed[0]["department_name"] == "IT"
    assert (await client.post(f"/api/incidents/{made['id']}/cancel")).status_code == 409


async def test_only_the_drafter_can_confirm_or_cancel(org, client_for, session_for):
    analyst = await org.member("analyst", ("IT",))
    made = await draft(analyst, session_for)
    for other in (await org.member("analyst", ("IT",)), await org.member("admin", all_departments=True)):
        for action in ("confirm", "cancel"):
            response = await client_for(other).post(f"/api/incidents/{made['id']}/{action}")
            assert response.status_code == 404
    assert (await client_for(analyst).post(f"/api/incidents/{made['id']}/cancel")).status_code == 204
    assert (await client_for(analyst).post(f"/api/incidents/{made['id']}/confirm")).status_code == 404


async def test_expired_draft_cannot_be_confirmed_and_is_deleted(org, client_for, session_for, database):
    analyst = await org.member("analyst", ("IT",))
    made = await draft(analyst, session_for)
    past = utcnow() - timedelta(seconds=1)
    async with database.begin() as connection:
        await connection.execute(update(SecurityIncident).values(draft_expires_at=past))
        await connection.execute(update(Job).values(run_after=past))
    assert (await client_for(analyst).post(f"/api/incidents/{made['id']}/confirm")).status_code == 409
    await drain()
    async with system_session(org.id) as db:
        assert await db.scalar(select(func.count()).select_from(SecurityIncident)) == 0


async def test_reporting_follows_the_role_setting(org, session_for):
    viewer = await org.member("viewer", ("IT",))
    assert "report_security_incident" not in viewer.auth.allowed_tools
    with pytest.raises(PermissionError):
        await draft(viewer, session_for)
    await org.set(incident_roles=["viewer"])
    allowed = await org.member("viewer", ("IT",))
    assert "report_security_incident" in allowed.auth.allowed_tools
    await draft(allowed, session_for)
    analyst = await org.member("analyst", ("IT",))
    assert "report_security_incident" not in analyst.auth.allowed_tools


async def test_repeats_are_limited(org, session_for):
    analyst = await org.member("analyst", ("IT",))
    first = await draft(analyst, session_for)
    assert (await draft(analyst, session_for))["id"] == first["id"]
    for n in range(4):
        await draft(analyst, session_for, summary=f"Case {n}")
    with pytest.raises(Exception, match="429"):
        await draft(analyst, session_for, summary="One too many")


async def test_list_and_status_follow_departments(org, client_for, session_for):
    analyst = await org.member("analyst", ("IT",))
    made = await draft(analyst, session_for)
    await client_for(analyst).post(f"/api/incidents/{made['id']}/confirm")
    hr_analyst = client_for(await org.member("analyst", ("HR",)))
    hr_admin = client_for(await org.member("admin", ("HR",)))
    it_admin = client_for(await org.member("admin", ("IT",)))
    path = f"/api/incidents/{made['id']}"
    assert (await hr_analyst.get("/api/incidents")).json() == []
    assert (await hr_admin.patch(path, json={"status": "closed"})).status_code == 404
    assert (await client_for(analyst).patch(path, json={"status": "closed"})).status_code == 403
    assert (await it_admin.patch(path, json={"status": "acknowledged"})).json()["status"] == "acknowledged"
    assert (await it_admin.patch(path, json={"status": "draft"})).status_code == 400
    assert len((await it_admin.get("/api/incidents", params={"status": "acknowledged"})).json()) == 1
    assert len((await it_admin.get("/api/incidents", params={"severity": "LOW"})).json()) == 0


async def test_failed_email_is_visible_to_admins(org, client_for, session_for, database, monkeypatch):
    async def refuse(*_):
        raise ConnectionError("smtp down for security@example.com")

    monkeypatch.setattr("app.services.email.send", refuse)
    analyst = await org.member("analyst", ("IT",))
    made = await draft(analyst, session_for)
    await client_for(analyst).post(f"/api/incidents/{made['id']}/confirm")
    for _ in range(5):
        await drain()
        async with database.begin() as connection:
            await connection.execute(
                update(Job).where(Job.type == "email").values(run_after=utcnow() - timedelta(seconds=1))
            )
    admin = client_for(await org.member("admin", ("IT",)))
    assert (await admin.get("/api/incidents")).json()[0]["email_status"] == "failed"
    assert (await admin.get("/api/audit/logs", params={"event": "EMAIL_FAILED"})).json()[0][
        "severity"
    ] == "HIGH"
