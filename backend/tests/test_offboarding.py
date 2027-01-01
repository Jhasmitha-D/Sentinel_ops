import io
import json
import zipfile
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text, update

from app.db.models import (
    Account,
    Base,
    Conversation,
    Job,
    Message,
    PlatformAuditLog,
    PolicyDocument,
    SecurityIncident,
    Tenant,
    UsageLedger,
    utcnow,
)
from app.db.session import identity_session, system_session
from app.services import storage
from app.services.offboarding import _storage
from app.worker.loop import drain
from tests.conftest import PASSWORD


async def fill(org, person):
    key = f"documents/{org.id}/one.txt"
    await _storage("save", key, b"Leave is 24 days.")
    async with system_session(org.id) as db:
        conversation = Conversation(tenant_id=org.id, user_id=person.user.id)
        db.add_all(
            [
                conversation,
                PolicyDocument(
                    tenant_id=org.id,
                    title="Leave",
                    filename="leave.txt",
                    category_id=org.categories["HR"].id,
                    department_id=org.departments["HR"].id,
                    access_level=1,
                    file_sha256="0" * 64,
                    storage_path=key,
                ),
                SecurityIncident(
                    tenant_id=org.id, reporter_id=person.user.id, summary="x", severity="LOW", status="open"
                ),
                UsageLedger(
                    tenant_id=org.id,
                    user_id=person.user.id,
                    purpose="chat",
                    provider="openai",
                    model="m",
                    cost=Decimal("0.5"),
                    status="settled",
                ),
            ]
        )
        await db.flush()
        db.add(
            Message(
                tenant_id=org.id,
                conversation_id=conversation.id,
                user_id=person.user.id,
                role="user",
                content="private chat",
            )
        )
        await db.commit()
    return key


async def rows_of(database, org) -> dict[str, int]:
    counts = {}
    async with database.connect() as connection:
        for table in Base.metadata.sorted_tables:
            if "tenant_id" in table.c and table.name != PlatformAuditLog.__tablename__:
                query = text(f"SELECT count(*) FROM {table.name} WHERE tenant_id = :id")
                if count := await connection.scalar(query, {"id": org.id}):
                    counts[table.name] = count
        if await connection.scalar(text("SELECT count(*) FROM tenants WHERE id = :id"), {"id": org.id}):
            counts["tenants"] = 1
    return counts


async def offboard(client, org, choice, **extra):
    body = {"choice": choice, "reason": "Contract ended", "confirm_name": org.tenant.name} | extra
    return await client.post(f"/api/platform/organisations/{org.id}/offboard", json=body)


async def test_needs_the_typed_name_a_reason_and_a_valid_date(org, platform_client):
    yesterday = (utcnow() - timedelta(days=1)).date().isoformat()
    for choice, extra in (
        ("delete_now", {"confirm_name": "acme"}),
        ("delete_now", {"reason": ""}),
        ("delete_now", {"keep_until": yesterday}),
        ("keep_until", {}),
        ("keep_until", {"keep_until": yesterday}),
    ):
        assert (await offboard(platform_client, org, choice, **extra)).status_code == 400
    async with identity_session() as db:
        assert (await db.get(Tenant, org.id)).status == "active"


async def test_delete_now_removes_only_this_organisation(make_org, platform_client, database, outbox):
    org, other = await make_org("A"), await make_org("B")
    alone = await org.member("viewer", ("HR",))
    shared = await org.member("admin", all_departments=True)
    elsewhere = await other.member("viewer", ("HR",), email=shared.email)
    mine, theirs = await fill(org, alone), await fill(other, elsewhere)
    before = await rows_of(database, other)
    assert (await offboard(platform_client, org, "delete_now")).json()["status"] == "offboarded"
    await drain()
    assert await rows_of(database, org) == {}
    assert await rows_of(database, other) == before
    with pytest.raises(FileNotFoundError):
        await _storage("read", mine)
    assert await _storage("read", theirs)
    async with identity_session() as db:
        assert set(await db.scalars(select(Account.email))) == {shared.email}
        actions = {e.action: e for e in await db.scalars(select(PlatformAuditLog))}
        assert actions["ORGANISATION_OFFBOARDED"].reason == "Contract ended"
        assert actions["ORGANISATION_OFFBOARDED"].choice == "delete_now"
        assert actions["ORGANISATION_DELETED"].tenant_name == "A"
        total = await db.scalar(text("SELECT platform_spend_since(now() - interval '1 day')"))
        assert total == 1, "the platform total still counts the deleted organisation's spend"


async def test_export_reaches_only_the_admin_then_everything_goes(
    org, platform_client, client_for, database, outbox
):
    viewer = await org.member("viewer", ("HR",))
    admin = await org.member("admin", all_departments=True)
    await org.set(mfa_policy="off")
    await fill(org, viewer)
    assert (await offboard(platform_client, org, "export_then_delete")).status_code == 200
    assert (await client_for(admin).get("/api/auth/me")).status_code == 401, "sessions end"
    login = {"email": viewer.email, "password": PASSWORD}
    assert (await client_for().post("/api/auth/login", json=login)).status_code == 401
    client = client_for()
    assert (
        await client.post("/api/auth/login", json={"email": admin.email, "password": PASSWORD})
    ).status_code == 200
    assert (await client.get("/api/auth/me")).json()["tenant_status"] == "offboarded"
    assert (await client.get("/api/organisation/users")).status_code == 401
    assert (await client.get("/api/organisation/export")).status_code == 404
    await drain()
    assert outbox[0]["to"] == [admin.email] and "export" in outbox[0]["subject"]
    file = await client.get("/api/organisation/export")
    assert file.headers["content-type"] == "application/zip"
    archive = zipfile.ZipFile(io.BytesIO(file.content))
    names = archive.namelist()
    assert archive.read(next(n for n in names if n.startswith("files/"))) == b"Leave is 24 days."
    assert {p["email"] for p in json.loads(archive.read("users.json"))} == {viewer.email, admin.email}
    assert b"private chat" not in b"".join(archive.read(n) for n in names)
    assert (await platform_client.get("/api/organisation/export")).status_code == 401
    async with identity_session() as db:
        job = await db.scalar(select(Job).where(Job.type == "offboard_delete"))
        assert job.run_after > utcnow() + timedelta(days=29)
        await db.execute(update(Job).where(Job.id == job.id).values(run_after=utcnow()))
        await db.commit()
    await drain()
    assert await rows_of(database, org) == {}
    with pytest.raises(FileNotFoundError):
        await _storage("read", f"exports/{org.id}/export.zip")


async def test_keep_until_waits_and_a_new_decision_replaces_it(org, platform_client, database):
    until = (utcnow() + timedelta(days=90)).date()
    kept = await offboard(platform_client, org, "keep_until", keep_until=until.isoformat())
    assert kept.json()["keep_until"] == until.isoformat()
    await drain()
    assert (await rows_of(database, org))["tenants"] == 1
    async with identity_session() as db:
        old = await db.scalar(select(Job).where(Job.type == "offboard_delete"))
        assert old.run_after.date() == until + timedelta(days=1)
    assert (await offboard(platform_client, org, "export_then_delete")).status_code == 200
    async with identity_session() as db:
        await db.execute(update(Job).where(Job.id == old.id).values(run_after=utcnow()))
        await db.commit()
    await drain()
    assert (await rows_of(database, org))["tenants"] == 1, "the older decision no longer deletes"
    async with identity_session() as db:
        assert await db.scalar(select(func.count()).select_from(Tenant)) == 1
    assert storage
