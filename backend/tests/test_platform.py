from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.core.security import PLATFORM_COOKIE
from app.db.models import (
    AccessRequest,
    Conversation,
    Message,
    PlatformAdmin,
    PlatformAuditLog,
    PolicyDocument,
    utcnow,
)
from app.db.session import identity_session, platform_access_session, system_session
from app.worker.loop import drain
from tests.conftest import PASSWORD, PASSWORD_HASH
from tests.helpers import assert_no_token, events, token_from, totp

NEW = {"name": "Initech", "admin_email": "Boss@Initech.example", "contract_terms": "Delete after 30 days"}


async def platform_log(action=None) -> list[PlatformAuditLog]:
    async with identity_session() as db:
        query = select(PlatformAuditLog).order_by(PlatformAuditLog.created_at)
        return list(await db.scalars(query.where(PlatformAuditLog.action == action) if action else query))


async def test_platform_sign_in_always_needs_mfa(database, client_for):
    async with identity_session() as db:
        db.add(PlatformAdmin(email="root@example.com", hashed_password=PASSWORD_HASH))
        await db.commit()
    client = client_for()
    login = {"email": "root@example.com", "password": PASSWORD}
    step = (await client.post("/api/platform/auth/login", json=login)).json()
    assert step["status"] == "mfa_setup_required"
    start = (await client.post("/api/platform/auth/mfa/setup", json={"challenge": step["challenge"]})).json()
    body = {"challenge": step["challenge"], "code": totp(start["secret"])}
    done = await client.post("/api/platform/auth/mfa/setup", json=body)
    assert len(done.json()["recovery_codes"]) == 10
    assert_no_token(done)
    assert (await client.get("/api/platform/auth/me")).json()["email"] == "root@example.com"
    step = (await client.post("/api/platform/auth/login", json=login)).json()
    assert step["status"] == "mfa_required"
    body = {"challenge": step["challenge"], "code": totp(start["secret"], 1)}
    assert (await client.post("/api/platform/auth/mfa/verify", json=body)).json() == {"status": "ok"}
    stolen = client.cookies[PLATFORM_COOKIE]
    assert (await client.post("/api/platform/auth/logout")).status_code == 200
    thief = client_for()
    thief.cookies.set(PLATFORM_COOKIE, stolen)
    assert (await thief.get("/api/platform/auth/me")).status_code == 401


async def test_platform_lockout(database, client_for):
    async with identity_session() as db:
        db.add(PlatformAdmin(email="root@example.com", hashed_password=PASSWORD_HASH))
        await db.commit()
    client = client_for()
    for password in ["wrong password"] * 5 + [PASSWORD]:
        login = {"email": "root@example.com", "password": password}
        assert (await client.post("/api/platform/auth/login", json=login)).status_code == 401


async def test_new_organisation_invites_its_first_admin(platform_client, client_for, outbox):
    created = (await platform_client.post("/api/platform/organisations", json=NEW)).json()
    assert created["status"] == "setup" and created["contract_terms"] == "Delete after 30 days"
    await drain()
    assert outbox[0]["to"] == ["boss@initech.example"] and "Initech" in outbox[0]["subject"]
    client = client_for()
    accept = {"token": token_from(outbox[0]), "password": "a long enough password"}
    assert (await client.post("/api/auth/invite/accept", json=accept)).status_code == 200
    login = {"email": "boss@initech.example", "password": "a long enough password"}
    step = (await client.post("/api/auth/login", json=login)).json()
    assert step["status"] == "mfa_setup_required", "MFA is on for Admins by default"
    people = (await platform_client.get(f"/api/platform/organisations/{created['id']}/users")).json()
    assert people["users"][0]["all_departments"] is True


async def test_suspend_and_reactivate(org, platform_client, client_for):
    person = await org.member()
    path = f"/api/platform/organisations/{org.id}"
    assert (await platform_client.patch(path, json={"status": "suspended"})).json()["status"] == "suspended"
    assert (await client_for(person).get("/api/auth/me")).status_code == 401
    login = {"email": person.email, "password": PASSWORD}
    assert (await client_for().post("/api/auth/login", json=login)).status_code == 401
    assert (await platform_client.patch(path, json={"status": "active"})).json()["status"] == "active"
    assert (await client_for().post("/api/auth/login", json=login)).status_code == 200


async def test_platform_grants_are_logged_in_both_places(org, platform_client):
    await org.member("admin", all_departments=True)
    person = await org.member()
    it = str(org.departments["IT"].id)
    path = f"/api/platform/organisations/{org.id}/users/{person.user.id}/grants"
    done = await platform_client.put(path, json={"department_ids": [it]})
    assert done.json()["department_ids"] == [it]
    assert (await events(org, "GRANTS_CHANGED"))[0].details["by_platform_admin"] is True
    assert await platform_log("GRANTS_CHANGED")


async def test_cap_change_is_logged(platform_client, database):
    from app.db.models import PlatformSetting

    assert (await platform_client.put("/api/platform/cap", json={"monthly_usd": 40})).status_code == 200
    async with identity_session() as db:
        assert (await db.get(PlatformSetting, 1)).monthly_cap_usd == 40
    assert "40" in (await platform_log("PLATFORM_CAP_CHANGED"))[0].reason
    assert (await platform_client.put("/api/platform/cap", json={"monthly_usd": -1})).status_code == 400


# ---------------------------------------------------------------- access requests


@pytest.fixture
def content():
    async def create(org):
        owner = await org.member("viewer", ("HR",))
        async with system_session(org.id) as db:
            conversation = Conversation(tenant_id=org.id, user_id=owner.user.id, title="Leave")
            db.add(conversation)
            await db.flush()
            db.add_all(
                [
                    Message(
                        tenant_id=org.id,
                        conversation_id=conversation.id,
                        user_id=owner.user.id,
                        role="user",
                        content="How much leave do I have?",
                    ),
                    PolicyDocument(
                        tenant_id=org.id,
                        title="Leave policy",
                        category_id=org.categories["HR"].id,
                        access_level=3,
                        file_sha256="0" * 64,
                    ),
                ]
            )
            await db.commit()
        return owner

    return create


async def test_platform_access_needs_approval_and_ends(make_org, platform_client, client_for, content):
    org, other = await make_org("A"), await make_org("B")
    await content(org)
    await content(other)
    base = f"/api/platform/organisations/{org.id}"
    admin = client_for(await org.member("admin", all_departments=True))
    assert (await platform_client.get(f"{base}/documents")).status_code == 403

    body = {"tenant_id": str(org.id), "reason": "Support ticket 12"}
    request = (await platform_client.post("/api/platform/access-requests", json=body)).json()
    assert request["status"] == "pending"
    assert (await platform_client.get(f"{base}/conversations")).status_code == 403
    listed = (await admin.get("/api/organisation/access-requests")).json()
    assert listed[0]["reason"] == "Support ticket 12"
    outsider = client_for(await other.member("admin", all_departments=True))
    decide = f"/api/organisation/access-requests/{request['id']}"
    until = (utcnow() + timedelta(hours=1)).isoformat()
    approve = {"decision": "approve", "expires_at": until}
    assert (await outsider.post(decide, json=approve)).status_code == 404
    for bad in (
        None,
        (utcnow() - timedelta(hours=1)).isoformat(),
        (utcnow() + timedelta(days=60)).isoformat(),
    ):
        assert (await admin.post(decide, json=approve | {"expires_at": bad})).status_code == 400
    assert (await admin.post(decide, json=approve)).json()["status"] == "approved"

    documents = (await platform_client.get(f"{base}/documents")).json()
    assert [d["title"] for d in documents] == ["Leave policy"]
    chats = (await platform_client.get(f"{base}/conversations")).json()
    assert chats[0]["messages"][0]["content"] == "How much leave do I have?"
    elsewhere = f"/api/platform/organisations/{other.id}/documents"
    assert (await platform_client.get(elsewhere)).status_code == 403
    assert len(await events(org, "PLATFORM_CONTENT_VIEWED")) == 2
    assert len(await platform_log("PLATFORM_CONTENT_VIEWED")) == 2
    assert "leave do I" not in str([vars(e) for e in await platform_log()])

    async with system_session(org.id) as db:
        pass
    async with identity_session() as db:
        admin_id = await db.scalar(select(PlatformAdmin.id))
    async with platform_access_session(org.id, admin_id) as db:
        assert len((await db.scalars(select(PolicyDocument))).all()) == 1
        with pytest.raises(Exception, match="row-level security"):
            db.add(
                PolicyDocument(
                    tenant_id=org.id,
                    title="x",
                    category_id=org.categories["HR"].id,
                    access_level=1,
                    file_sha256="0" * 64,
                )
            )
            await db.flush()


async def test_row_security_ends_expired_access(org, platform_client, database, content):
    await content(org)
    body = {"tenant_id": str(org.id), "reason": "Support"}
    await platform_client.post("/api/platform/access-requests", json=body)
    async with identity_session() as db:
        admin_id = await db.scalar(select(PlatformAdmin.id))

    async def visible() -> int:
        async with platform_access_session(org.id, admin_id) as db:
            return len((await db.scalars(select(Conversation))).all())

    assert await visible() == 0
    for expires, count in ((timedelta(hours=1), 1), (timedelta(seconds=-1), 0)):
        async with database.begin() as connection:
            await connection.execute(
                update(AccessRequest).values(status="approved", expires_at=utcnow() + expires)
            )
        assert await visible() == count
    response = await platform_client.get(f"/api/platform/organisations/{org.id}/conversations")
    assert response.status_code == 403
    assert (await platform_client.get("/api/platform/access-requests")).json()[0]["status"] == "expired"


async def test_admin_can_end_approved_access(org, platform_client, client_for):
    admin = client_for(await org.member("admin", all_departments=True))
    body = {"tenant_id": str(org.id), "reason": "Support"}
    request = (await platform_client.post("/api/platform/access-requests", json=body)).json()
    decide = f"/api/organisation/access-requests/{request['id']}"
    until = (utcnow() + timedelta(hours=1)).isoformat()
    await admin.post(decide, json={"decision": "approve", "expires_at": until})
    assert (await admin.post(decide, json={"decision": "deny"})).json()["status"] == "denied"
    path = f"/api/platform/organisations/{org.id}/documents"
    assert (await platform_client.get(path)).status_code == 403
