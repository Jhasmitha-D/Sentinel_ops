"""Every role against every endpoint of the backend thread, and identifiers of other organisations."""

import uuid

import pytest
from sqlalchemy import delete, select

from app.core.security import ACCESS_COOKIE
from app.db.models import SecurityIncident, User, UserDepartment
from app.db.session import identity_session, system_session
from tests.helpers import events

ID = str(uuid.uuid4())
OPEN = {"viewer", "analyst", "hr_admin", "org_admin"}
ANALYST_UP = OPEN - {"viewer"}
ADMINS = {"hr_admin", "org_admin"}
ORG_ADMIN = {"org_admin"}
NAME = {"name": "New"}
GRANTS = {"all_departments": False, "department_ids": []}

# method, path, body, who may call it. {id} stands for an identifier that does not exist.
ENDPOINTS = [
    ("GET", "/api/auth/me", None, OPEN),
    ("PATCH", "/api/auth/me", {"language": "en"}, OPEN),
    ("POST", "/api/incidents/{id}/confirm", None, OPEN),
    ("POST", "/api/incidents/{id}/cancel", None, OPEN),
    ("GET", "/api/incidents", None, ANALYST_UP),
    ("PATCH", "/api/incidents/{id}", {"status": "closed"}, ADMINS),
    ("GET", "/api/audit/logs", None, ANALYST_UP),
    ("GET", "/api/organisation/categories", None, OPEN),
    ("GET", "/api/organisation/departments", None, ADMINS),
    ("POST", "/api/organisation/departments", NAME, ORG_ADMIN),
    ("PATCH", "/api/organisation/departments/{id}", NAME, ORG_ADMIN),
    ("DELETE", "/api/organisation/departments/{id}", None, ORG_ADMIN),
    ("POST", "/api/organisation/categories", NAME, ORG_ADMIN),
    ("PATCH", "/api/organisation/categories/{id}", NAME, ORG_ADMIN),
    ("DELETE", "/api/organisation/categories/{id}", None, ORG_ADMIN),
    ("GET", "/api/organisation/users", None, ORG_ADMIN),
    ("POST", "/api/organisation/users", {"email": "x@example.com", "role": "viewer"}, ORG_ADMIN),
    ("PATCH", "/api/organisation/users/{id}", {"role": "viewer"}, ORG_ADMIN),
    ("PUT", "/api/organisation/users/{id}/grants", GRANTS, ORG_ADMIN),
    ("POST", "/api/organisation/users/{id}/reset", None, ORG_ADMIN),
    ("GET", "/api/organisation/approved-contacts", None, ORG_ADMIN),
    ("POST", "/api/organisation/approved-contacts", {"type": "phone", "value": "+914422223333"}, ORG_ADMIN),
    ("DELETE", "/api/organisation/approved-contacts/{id}", None, ORG_ADMIN),
    ("GET", "/api/organisation/settings", None, ORG_ADMIN),
    ("PATCH", "/api/organisation/settings", {"citations": False}, ORG_ADMIN),
    ("GET", "/api/organisation/spend", None, ORG_ADMIN),
    ("GET", "/api/organisation/access-requests", None, ORG_ADMIN),
    ("POST", "/api/organisation/access-requests/{id}", {"decision": "deny"}, ORG_ADMIN),
    ("GET", "/api/organisation/export", None, ORG_ADMIN),
    ("GET", "/api/documents", None, OPEN),
    ("POST", "/api/documents/upload", None, ADMINS),
    ("POST", "/api/documents/{id}/versions", None, ADMINS),
    ("GET", "/api/documents/{id}/versions", None, ORG_ADMIN),
    ("GET", "/api/documents/{id}/versions/1/file", None, ORG_ADMIN),
    ("DELETE", "/api/documents/{id}?confirm=true", None, ADMINS),
    ("DELETE", "/api/documents/{id}/permanent?confirm=true", None, ORG_ADMIN),
    ("POST", "/api/chat/stream", {"message": "", "language": "en"}, OPEN),
    ("GET", "/api/chat/conversations", None, OPEN),
    ("GET", "/api/chat/conversations/{id}", None, OPEN),
    ("DELETE", "/api/chat/conversations/{id}", None, OPEN),
]
# These are called without a valid body, so an allowed call stops at 400.
INCOMPLETE = {"/api/documents/upload", "/api/documents/{id}/versions", "/api/chat/stream"}
PLATFORM = [
    ("GET", "/api/platform/auth/me", None),
    ("POST", "/api/platform/auth/logout", None),
    ("GET", "/api/platform/organisations", None),
    ("POST", "/api/platform/organisations", {"name": "Xy", "admin_email": "x@example.com"}),
    ("PATCH", "/api/platform/organisations/{id}", {"name": "Xy"}),
    (
        "POST",
        "/api/platform/organisations/{id}/offboard",
        {"choice": "delete_now", "reason": "why", "confirm_name": "x"},
    ),
    ("GET", "/api/platform/organisations/{id}/users", None),
    ("PUT", "/api/platform/organisations/{id}/users/{id}/grants", GRANTS),
    ("GET", "/api/platform/organisations/{id}/documents", None),
    ("GET", "/api/platform/organisations/{id}/conversations", None),
    ("PUT", "/api/platform/cap", {"monthly_usd": 1}),
    ("GET", "/api/platform/usage", None),
    ("GET", "/api/platform/access-requests", None),
    ("POST", "/api/platform/access-requests", {"tenant_id": ID, "reason": "why"}),
]
PUBLIC = {
    "/health",
    "/health/ready",
    "/api/auth/login",
    "/api/auth/select-organisation",
    "/api/auth/mfa/verify",
    "/api/auth/mfa/setup",
    "/api/auth/refresh",
    "/api/auth/logout",
    "/api/auth/invite/accept",
    "/api/auth/forgot",
    "/api/auth/reset",
    "/api/auth/google/start",
    "/api/auth/google/callback",
    "/api/platform/auth/login",
    "/api/platform/auth/mfa/verify",
    "/api/platform/auth/mfa/setup",
}


async def people(org):
    return {
        "viewer": await org.member("viewer", ("HR",)),
        "analyst": await org.member("analyst", ("HR",)),
        "hr_admin": await org.member("admin", ("HR",)),
        "org_admin": await org.member("admin", all_departments=True),
    }


async def call(client, method, path, body):
    return await client.request(method, path.replace("{id}", ID), json=body)


def test_every_route_is_covered():
    """A new route must be added to the lists above."""
    import re

    from app.main import app

    tested = {(m, p.split("?")[0].replace("/1/", "/{id}/")) for m, p, *_ in ENDPOINTS + PLATFORM}
    for path, operations in app.openapi()["paths"].items():
        if path in PUBLIC:
            continue
        for method in operations:
            assert (method.upper(), re.sub(r"\{\w+\}", "{id}", path)) in tested, f"{method} {path}"


@pytest.mark.parametrize("role", sorted(OPEN))
async def test_role_matrix(org, client_for, role):
    client = client_for((await people(org))[role])
    wrong = []
    for method, path, body, allowed in ENDPOINTS:
        status = (await call(client, method, path, body)).status_code
        # An allowed call on a missing identifier is 404.
        if role in allowed and method == "POST" and path in INCOMPLETE and status == 400:
            continue
        expected = {200, 201, 202, 204, 404} if role in allowed else {403}
        if status not in expected:
            wrong.append((method, path, status))
    assert wrong == []


async def test_refusals_are_logged(org, client_for):
    viewer = await org.member("viewer", ("HR",))
    path = f"/api/organisation/users/{ID}/reset"
    assert (await client_for(viewer).post(path)).status_code == 403
    entry = (await events(org, "ACCESS_DENIED"))[0]
    assert entry.user_id == viewer.user.id and entry.department_ids == [org.departments["HR"].id]
    assert entry.details == {"method": "POST", "path": "/api/organisation/users/{user_id}/reset"}


async def test_nothing_works_without_signing_in(client_for):
    client = client_for()
    for method, path, body, *_ in ENDPOINTS + PLATFORM:
        assert (await call(client, method, path, body)).status_code == 401, path


async def test_organisation_people_are_not_platform_admins(org, client_for):
    client = client_for((await people(org))["org_admin"])
    for method, path, body in PLATFORM:
        assert (await call(client, method, path, body)).status_code == 401, path


async def test_platform_admin_has_no_organisation_access(org, platform_client):
    for method, path, body, _ in ENDPOINTS:
        assert (await call(platform_client, method, path, body)).status_code == 401, path


async def test_identifiers_of_another_organisation_are_hidden(make_org, client_for):
    mine, other = await make_org("A"), await make_org("B")
    client = client_for(await mine.member("admin", all_departments=True))
    victim = await other.member("analyst", ("HR",))
    async with system_session(other.id) as db:
        incident = SecurityIncident(
            tenant_id=other.id, reporter_id=victim.user.id, summary="x", severity="LOW", status="open"
        )
        db.add(incident)
        await db.commit()
    department, category = other.departments["HR"].id, other.categories["HR"].id
    for method, path, body in [
        ("PATCH", f"users/{victim.user.id}", {"role": "admin"}),
        ("PUT", f"users/{victim.user.id}/grants", GRANTS),
        ("POST", f"users/{victim.user.id}/reset", None),
        ("PATCH", f"departments/{department}", NAME),
        ("DELETE", f"departments/{department}", None),
        ("PATCH", f"categories/{category}", NAME),
        ("DELETE", f"categories/{category}", None),
    ]:
        assert (await client.request(method, f"/api/organisation/{path}", json=body)).status_code == 404, path
    for method, suffix, body in [
        ("POST", "/confirm", None),
        ("POST", "/cancel", None),
        ("PATCH", "", {"status": "closed"}),
    ]:
        response = await client.request(method, f"/api/incidents/{incident.id}{suffix}", json=body)
        assert response.status_code == 404
    someone = await mine.member()
    foreign = {"all_departments": False, "department_ids": [str(department)]}
    response = await client.put(f"/api/organisation/users/{someone.user.id}/grants", json=foreign)
    assert response.status_code == 400


async def test_department_admin_lists_only_granted_departments(org, client_for):
    client = client_for((await people(org))["hr_admin"])
    names = [d["name"] for d in (await client.get("/api/organisation/departments")).json()]
    assert names == ["HR"]


async def test_grant_removal_works_on_the_next_request(org, client_for):
    people_ = await people(org)
    admin, analyst = client_for(people_["org_admin"]), client_for(people_["analyst"])
    path = f"/api/organisation/users/{people_['analyst'].user.id}/grants"
    it = str(org.departments["IT"].id)
    assert [d["name"] for d in (await analyst.get("/api/auth/me")).json()["departments"]] == ["HR"]
    changed = await admin.put(path, json={"all_departments": False, "department_ids": [it]})
    assert changed.json()["department_ids"] == [it] and changed.json()["primary_department_id"] == it
    assert [d["name"] for d in (await analyst.get("/api/auth/me")).json()["departments"]] == ["IT"]
    await admin.put(path, json=GRANTS)
    assert (await analyst.get("/api/auth/me")).json()["departments"] == []
    assert len(await events(org, "GRANTS_CHANGED")) == 2


async def test_role_change_works_on_the_next_request(org, client_for):
    people_ = await people(org)
    admin, analyst = client_for(people_["org_admin"]), client_for(people_["analyst"])
    assert (await analyst.get("/api/audit/logs")).status_code == 200
    await admin.patch(f"/api/organisation/users/{people_['analyst'].user.id}", json={"role": "viewer"})
    assert (await analyst.get("/api/audit/logs")).status_code == 403


async def test_nobody_changes_their_own_grants_role_or_status(org, client_for):
    admin = (await people(org))["org_admin"]
    client = client_for(admin)
    path = f"/api/organisation/users/{admin.user.id}"
    assert (await client.put(f"{path}/grants", json=GRANTS)).status_code == 403
    for body in ({"role": "viewer"}, {"status": "disabled"}):
        assert (await client.patch(path, json=body)).status_code == 403
    invite = {"email": admin.email, "role": "admin", "all_departments": True}
    assert (await client.post("/api/organisation/users", json=invite)).status_code == 403


async def test_request_bodies_cannot_carry_extra_fields(org, client_for):
    client = client_for(await org.member("viewer"))
    response = await client.patch("/api/auth/me", json={"language": "en", "role": "admin"})
    assert response.status_code == 400


async def test_token_of_one_organisation_cannot_name_another(make_org, client_for):
    """Even a validly signed token is refused if its person is not in the organisation it names."""
    import jwt

    from app.core.config import get_settings

    mine, other = await make_org("A"), await make_org("B")
    person = await mine.member("admin", all_departments=True)
    key = get_settings().jwt_secret
    claims = jwt.decode(person.cookies[ACCESS_COOKIE], key, algorithms=["HS256"], audience="sentinel-app")
    client = client_for(person)
    client.cookies.set(ACCESS_COOKIE, jwt.encode(claims | {"tid": str(other.id)}, key, algorithm="HS256"))
    responses = [await client.get("/api/auth/me")]
    client.cookies.clear()
    client.cookies.set(ACCESS_COOKIE, jwt.encode(claims, "x" * 40, algorithm="HS256"))
    responses.append(await client.get("/api/auth/me"))
    assert [r.status_code for r in responses] == [401, 401]


async def test_disabled_person_is_out_here_but_not_elsewhere(make_org, client_for):
    first, second = await make_org("A"), await make_org("B")
    admin = client_for(await first.member("admin", all_departments=True))
    person = await first.member()
    elsewhere = await second.member(email=person.email)
    path = f"/api/organisation/users/{person.user.id}"
    assert (await admin.patch(path, json={"status": "disabled"})).json()["status"] == "disabled"
    assert (await client_for(person).get("/api/auth/me")).status_code == 401
    assert (await client_for(elsewhere).get("/api/auth/me")).status_code == 200
    assert (await admin.patch(path, json={"status": "active"})).json()["status"] == "active"


async def test_disabling_cannot_skip_an_invite(org, client_for):
    admin = client_for(await org.member("admin", all_departments=True))
    body = {"email": "new@example.com", "role": "viewer"}
    person = (await admin.post("/api/organisation/users", json=body)).json()
    path = f"/api/organisation/users/{person['id']}"
    await admin.patch(path, json={"status": "disabled"})
    assert (await admin.patch(path, json={"status": "active"})).json()["status"] == "invited"


async def test_the_last_admin_stays(org, platform_client):
    admin = await org.member("admin", all_departments=True)
    path = f"/api/platform/organisations/{org.id}/users/{admin.user.id}/grants"
    assert (await platform_client.put(path, json=GRANTS)).status_code == 409
    async with identity_session() as db:
        assert (await db.get(User, admin.user.id)).all_departments is True
        await db.execute(delete(UserDepartment))
        assert (await db.scalars(select(User.status))).all() == ["active"]
