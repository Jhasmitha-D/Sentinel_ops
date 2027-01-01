"""People in an organisation: invites, roles, grants. Callers hold an identity-role transaction."""

import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import AuthContext
from app.db.models import (
    Account,
    AuthSession,
    Department,
    Invite,
    Tenant,
    TenantSetting,
    User,
    UserDepartment,
    utcnow,
)
from app.db.session import as_identity
from app.services.audit_proof import record_security_event
from app.services.errors import Conflict, Forbidden, Invalid, NotFound
from app.services.identity import queue_reset
from app.worker.queue import enqueue_job

INVITE_LIFE = timedelta(hours=72)


@dataclass(frozen=True)
class GrantSet:
    all_departments: bool
    department_ids: frozenset[uuid.UUID]
    primary_department_id: uuid.UUID | None


async def _checked(db: AsyncSession, tenant_id: uuid.UUID, grants: GrantSet) -> GrantSet:
    known = set(await db.scalars(select(Department.id).where(Department.tenant_id == tenant_id)))
    primary = grants.primary_department_id
    if not grants.department_ids <= known or (primary and primary not in known):
        raise Invalid("Choose departments of this organisation.")
    if primary is None and len(grants.department_ids) == 1:
        primary = next(iter(grants.department_ids))
    if primary is None and grants.department_ids:
        raise Invalid("Choose the primary department, which pays for this person's AI use.")
    if primary and not grants.all_departments and primary not in grants.department_ids:
        raise Invalid("The primary department must be one of the granted departments.")
    return GrantSet(grants.all_departments, grants.department_ids, primary)


async def list_users(
    db: AsyncSession, tenant_id: uuid.UUID, limit: int = 200, offset: int = 0
) -> list[dict[str, Any]]:
    rows = await db.execute(
        select(User, Account.email)
        .join(Account, Account.id == User.account_id)
        .where(User.tenant_id == tenant_id)
        .order_by(Account.email)
        .limit(limit)
        .offset(offset)
    )
    people = [(user, email) for user, email in rows]
    granted: dict[uuid.UUID, list[uuid.UUID]] = {}
    for user_id, department_id in await db.execute(
        select(UserDepartment.user_id, UserDepartment.department_id).where(
            UserDepartment.user_id.in_([user.id for user, _ in people])
        )
    ):
        granted.setdefault(user_id, []).append(department_id)
    return [_view(user, email, granted.get(user.id, [])) for user, email in people]


def _view(user: User, email: str, department_ids: list[uuid.UUID]) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": email,
        "role": user.role,
        "status": user.status,
        "all_departments": user.all_departments,
        "department_ids": sorted(department_ids),
        "primary_department_id": user.primary_department_id,
        "created_at": user.created_at,
    }


async def _view_one(db: AsyncSession, user: User) -> dict[str, Any]:
    email = await db.scalar(select(Account.email).where(Account.id == user.account_id))
    ids = await db.scalars(select(UserDepartment.department_id).where(UserDepartment.user_id == user.id))
    return _view(user, email, list(ids))


async def _get_user(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID) -> User:
    user = await db.scalar(
        select(User).where(User.id == user_id, User.tenant_id == tenant_id).with_for_update()
    )
    if user is None:
        raise NotFound("Person not found.")
    return user


async def invite(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    email: str,
    role: str,
    grants: GrantSet,
    actor_id: uuid.UUID | None,
) -> dict[str, Any]:
    """Create the membership and queue the invite. Inviting an invited person again sends a new link."""
    grants = await _checked(db, tenant_id, grants)
    await db.execute(insert(Account).values(id=uuid.uuid4(), email=email).on_conflict_do_nothing())
    account_id = await db.scalar(select(Account.id).where(Account.email == email))
    user = await db.scalar(
        select(User).where(User.tenant_id == tenant_id, User.account_id == account_id).with_for_update()
    )
    if user and user.status != "invited":
        raise Conflict("This person is already in your organisation.")
    if user is None:
        language = await db.scalar(
            select(TenantSetting.default_language).where(TenantSetting.tenant_id == tenant_id)
        )
        user = User(tenant_id=tenant_id, account_id=account_id, role=role, language=language or "en")
        db.add(user)
        await db.flush()
    user.role = role
    await _write_grants(db, user, grants, actor_id)
    await db.execute(
        update(Invite).where(Invite.user_id == user.id, Invite.used_at.is_(None)).values(expires_at=utcnow())
    )
    link = Invite(tenant_id=tenant_id, user_id=user.id, expires_at=utcnow() + INVITE_LIFE)
    db.add(link)
    await db.flush()
    await enqueue_job(db, None, "email", {"kind": "invite", "invite_id": str(link.id)})
    await record_security_event(
        db=db,
        tenant_id=tenant_id,
        user_id=actor_id,
        event_type="USER_INVITED",
        severity="MEDIUM",
        details={"invited_user_id": user.id, "role": role, **_grant_details(grants)},
        department_ids=[],
    )
    return await _view_one(db, user)


def _grant_details(grants: GrantSet) -> dict[str, Any]:
    return {
        "all_departments": grants.all_departments,
        "department_ids": sorted(grants.department_ids),
        "primary_department_id": grants.primary_department_id,
    }


async def _write_grants(db: AsyncSession, user: User, grants: GrantSet, actor_id: uuid.UUID | None) -> None:
    user.all_departments = grants.all_departments
    user.primary_department_id = grants.primary_department_id
    current = set(
        await db.scalars(select(UserDepartment.department_id).where(UserDepartment.user_id == user.id))
    )
    removed = current - grants.department_ids
    if removed:
        await db.execute(
            delete(UserDepartment).where(
                UserDepartment.user_id == user.id, UserDepartment.department_id.in_(removed)
            )
        )
    for department_id in sorted(grants.department_ids - current):
        db.add(
            UserDepartment(
                tenant_id=user.tenant_id, user_id=user.id, department_id=department_id, granted_by=actor_id
            )
        )
    await db.flush()


async def set_grants(
    db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, grants: GrantSet, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    user = await _get_user(db, tenant_id, user_id)
    grants = await _checked(db, tenant_id, grants)
    before = await _view_one(db, user)
    await _write_grants(db, user, grants, actor_id)
    await _keep_an_admin(db, tenant_id)
    await record_security_event(
        db=db,
        tenant_id=tenant_id,
        user_id=actor_id,
        event_type="GRANTS_CHANGED",
        severity="MEDIUM",
        details={
            "target_user_id": user.id,
            "before": {k: before[k] for k in ("all_departments", "department_ids", "primary_department_id")},
            "after": _grant_details(grants),
            "by_platform_admin": actor_id is None,
        },
        department_ids=[],
    )
    return await _view_one(db, user)


async def _keep_an_admin(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """Without an organisation-wide Admin nobody could manage the organisation or approve access."""
    await db.flush()
    await db.execute(select(Tenant.id).where(Tenant.id == tenant_id).with_for_update())
    remaining = await db.scalar(
        select(func.count())
        .select_from(User)
        .where(
            User.tenant_id == tenant_id,
            User.role == "admin",
            User.all_departments,
            User.status.in_(("active", "invited")),
        )
    )
    if not remaining:
        raise Conflict("The organisation needs at least one organisation-wide Admin.")


# ---------------------------------------------------------------- actions by an organisation-wide Admin


def _not_self(auth: AuthContext, user_id: uuid.UUID) -> None:
    if user_id == auth.user_id:
        raise Forbidden("You cannot change your own role, status or grants.")


async def list_for_admin(
    db: AsyncSession, auth: AuthContext, limit: int, offset: int
) -> list[dict[str, Any]]:
    async with as_identity(db):
        return await list_users(db, auth.tenant_id, limit, offset)


async def invite_by_admin(
    db: AsyncSession, auth: AuthContext, email: str, role: str, grants: GrantSet
) -> dict[str, Any]:
    if email == auth.email:
        raise Forbidden("You cannot change your own role, status or grants.")
    async with as_identity(db):
        person = await invite(db, auth.tenant_id, email, role, grants, auth.user_id)
    await db.commit()
    return person


async def grant_by_admin(
    db: AsyncSession, auth: AuthContext, user_id: uuid.UUID, grants: GrantSet
) -> dict[str, Any]:
    _not_self(auth, user_id)
    async with as_identity(db):
        person = await set_grants(db, auth.tenant_id, user_id, grants, auth.user_id)
    await db.commit()
    return person


async def update_by_admin(
    db: AsyncSession, auth: AuthContext, user_id: uuid.UUID, role: str | None, status: str | None
) -> dict[str, Any]:
    _not_self(auth, user_id)
    async with as_identity(db):
        user = await _get_user(db, auth.tenant_id, user_id)
        changes: dict[str, Any] = {}
        if role and role != user.role:
            changes["role"] = {"from": user.role, "to": role}
            user.role = role
        if status == "disabled" and user.status != "disabled":
            changes["status"] = {"from": user.status, "to": "disabled"}
            user.status = "disabled"
            # Only this organisation's sessions end. The account keeps working elsewhere.
            await db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
        if status == "active" and user.status == "disabled":
            uses = (await db.scalars(select(Invite.used_at).where(Invite.user_id == user.id))).all()
            # Someone who never accepted goes back to invited and still has to accept.
            user.status = "invited" if uses and not any(uses) else "active"
            changes["status"] = {"from": "disabled", "to": user.status}
        if changes:
            await _keep_an_admin(db, auth.tenant_id)
            await record_security_event(
                db=db,
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                event_type="USER_CHANGED",
                severity="MEDIUM",
                details={"target_user_id": user.id, **changes},
                department_ids=[],
            )
        person = await _view_one(db, user)
    await db.commit()
    return person


async def reset_by_admin(db: AsyncSession, auth: AuthContext, user_id: uuid.UUID) -> None:
    """Sends the person a link. The Admin never sees or sets the password."""
    async with as_identity(db):
        user = await _get_user(db, auth.tenant_id, user_id)
        if user.status != "active":
            raise Conflict("Only an active person can reset a password. Send the invite again instead.")
        await queue_reset(db, user.account_id)
        await record_security_event(
            db=db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            event_type="PASSWORD_RESET_SENT",
            severity="MEDIUM",
            details={"target_user_id": user.id},
            department_ids=[],
        )
    await db.commit()
