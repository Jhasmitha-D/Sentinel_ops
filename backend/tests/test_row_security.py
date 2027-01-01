"""The database itself separates organisations, departments and levels, whatever the code asks for."""

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import ProgrammingError

from app.db.models import (
    Account,
    Base,
    Conversation,
    DocumentChunk,
    PlatformAdmin,
    PlatformAuditLog,
    PolicyDocument,
    User,
    UserDepartment,
)
from app.db.session import identity_session, system_session
from app.main import check_database_account


def document(org, department=None, level=1, **extra) -> PolicyDocument:
    return PolicyDocument(
        tenant_id=org.id,
        title=f"{department}-{level}",
        category_id=org.categories["HR"].id,
        department_id=org.departments[department].id if department else None,
        access_level=level,
        file_sha256="0" * 64,
        **extra,
    )


async def titles(db) -> set[str]:
    return set(await db.scalars(select(PolicyDocument.title)))


async def test_application_account_cannot_bypass(database):
    await check_database_account()


async def test_every_organisation_table_has_forced_row_security(database):
    async with database.connect() as connection:
        rows = await connection.execute(
            text("SELECT relname FROM pg_class WHERE relrowsecurity AND relforcerowsecurity")
        )
        secured = set(rows.scalars())
    assert {t.name for t in Base.metadata.sorted_tables} <= secured


async def test_documents_by_organisation_department_level_and_version(make_org, session_for):
    org, other = await make_org("A"), await make_org("B")
    for owner in (org, other):
        async with system_session(owner.id) as db:
            db.add_all(
                [
                    document(owner),
                    document(owner, "HR", 1),
                    document(owner, "HR", 3),
                    document(owner, "IT", 2),
                    document(owner, "HR", 2, is_current=False),
                ]
            )
            await db.commit()
    viewer = await org.member("viewer", ("HR",))
    analyst = await org.member("analyst", ("IT",))
    admin = await org.member("admin", all_departments=True)
    async with session_for(viewer) as db:
        assert await titles(db) == {"None-1", "HR-1"}
        assert await db.scalar(select(func.count()).where(PolicyDocument.tenant_id == other.id)) == 0
    async with session_for(analyst) as db:
        assert await titles(db) == {"None-1", "IT-2"}
    async with session_for(admin) as db:
        assert await titles(db) == {"None-1", "HR-1", "HR-3", "IT-2", "HR-2"}


@pytest.mark.parametrize("role,allowed", [("viewer", False), ("analyst", False), ("admin", True)])
async def test_only_admins_write_documents(org, session_for, role, allowed):
    member = await org.member(role, ("HR",))
    async with session_for(member) as db:
        db.add(document(org, "HR"))
        if allowed:
            await db.commit()
        else:
            with pytest.raises(ProgrammingError, match="row-level security"):
                await db.commit()


@pytest.mark.parametrize("department", [None, "IT"])
async def test_department_admin_writes_only_own_departments(org, session_for, department):
    member = await org.member("admin", ("HR",))
    async with session_for(member) as db:
        db.add(document(org, department))
        with pytest.raises(ProgrammingError, match="row-level security"):
            await db.commit()


async def test_cannot_write_into_another_organisation(make_org, session_for):
    org, other = await make_org("A"), await make_org("B")
    admin = await org.member("admin", all_departments=True)
    async with session_for(admin) as db:
        db.add(document(other))
        with pytest.raises(ProgrammingError, match="row-level security"):
            await db.commit()


@pytest.mark.parametrize("model", [Account, PlatformAdmin, PlatformAuditLog])
async def test_organisation_sessions_cannot_read_accounts_or_platform_tables(org, session_for, model):
    admin = await org.member("admin", all_departments=True)
    async with session_for(admin) as db:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await db.execute(select(model))


@pytest.mark.parametrize("model", [PolicyDocument, DocumentChunk, Conversation])
async def test_platform_services_cannot_read_content(database, model):
    async with identity_session() as db:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await db.execute(select(model))


async def test_scope_survives_commit_and_does_not_leak(org, session_for):
    member = await org.member("viewer", ("HR",))
    async with session_for(member) as db:
        assert await db.scalar(select(func.count()).select_from(User)) == 1
        await db.commit()
        assert await db.scalar(select(func.count()).select_from(User)) == 1
    from app.db.session import get_engine

    async with get_engine().connect() as connection:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await connection.execute(text("SELECT * FROM users"))


async def test_people_cannot_grant_themselves(org, session_for):
    member = await org.member("admin", ("HR",))
    async with session_for(member) as db:
        db.add(
            UserDepartment(tenant_id=org.id, user_id=member.user.id, department_id=org.departments["IT"].id)
        )
        with pytest.raises(ProgrammingError, match="row-level security"):
            await db.commit()


async def test_chats_are_private_even_from_admins(org, session_for):
    owner = await org.member("viewer")
    admin = await org.member("admin", all_departments=True)
    async with session_for(owner) as db:
        db.add(Conversation(tenant_id=org.id, user_id=owner.user.id, title="Mine"))
        await db.commit()
    async with session_for(admin) as db:
        assert (await db.scalars(select(Conversation))).all() == []
