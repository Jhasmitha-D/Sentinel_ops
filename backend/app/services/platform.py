"""Platform administration: organisations, cap, usage, grants and approved access to content."""

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import AuthContext
from app.db.models import (
    AccessRequest,
    AuthSession,
    Category,
    Conversation,
    Department,
    Message,
    PlatformSetting,
    PolicyDocument,
    Tenant,
    TenantSetting,
    User,
    utcnow,
)
from app.db.session import identity_session, platform_access_session
from app.services import membership
from app.services.audit_proof import record_security_event
from app.services.errors import Conflict, Forbidden, Invalid, NotFound
from app.services.identity import emails_of_users
from app.services.membership import GrantSet
from app.services.organisation import TenantSettings
from app.services.platform_auth import PlatformAuth, log_platform_event
from app.worker.queue import enqueue_job

MAX_ACCESS = timedelta(days=30)


async def _tenant(db: AsyncSession, tenant_id: uuid.UUID) -> Tenant:
    tenant = await db.get(Tenant, tenant_id, with_for_update=True)
    if tenant is None:
        raise NotFound("Organisation not found.")
    return tenant


# ---------------------------------------------------------------- organisations


async def list_organisations(limit: int, offset: int) -> list[Tenant]:
    async with identity_session() as db:
        return list(
            await db.scalars(select(Tenant).order_by(Tenant.name, Tenant.id).limit(limit).offset(offset))
        )


async def create_organisation(auth: PlatformAuth, name: str, admin_email: str, contract_terms: str) -> Tenant:
    """Create the organisation with the design's defaults and invite its first Admin."""
    async with identity_session() as db:
        tenant = Tenant(name=name, contract_terms=contract_terms)
        db.add(tenant)
        await db.flush()
        db.add(TenantSetting(tenant_id=tenant.id))
        await db.flush()
        await membership.invite(db, tenant.id, admin_email, "admin", GrantSet(True, frozenset(), None), None)
        log_platform_event(db, "ORGANISATION_CREATED", auth.id, auth.email, tenant)
        await db.commit()
        return tenant


async def update_organisation(
    auth: PlatformAuth,
    tenant_id: uuid.UUID,
    name: str | None,
    status: str | None,
    contract_terms: str | None,
) -> Tenant:
    async with identity_session() as db:
        tenant = await _tenant(db, tenant_id)
        if tenant.status == "offboarded":
            raise Conflict("This organisation is leaving and cannot be changed.")
        if name:
            tenant.name = name
        if contract_terms is not None:
            tenant.contract_terms = contract_terms
        if name or contract_terms is not None:
            log_platform_event(db, "ORGANISATION_CHANGED", auth.id, auth.email, tenant)
        if status == "suspended" and tenant.status != "suspended":
            tenant.status = "suspended"
            await _end_sessions(db, tenant_id)
            await _log_in_tenant(db, tenant_id, "ORGANISATION_SUSPENDED")
            log_platform_event(db, "ORGANISATION_SUSPENDED", auth.id, auth.email, tenant)
        if status == "active" and tenant.status == "suspended":
            settings = TenantSettings.model_validate(await db.get_one(TenantSetting, tenant_id))
            tenant.status = "active" if settings.ready else "setup"
            await _log_in_tenant(db, tenant_id, "ORGANISATION_REACTIVATED")
            log_platform_event(db, "ORGANISATION_REACTIVATED", auth.id, auth.email, tenant)
        await db.commit()
        return tenant


async def _end_sessions(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    members = select(User.id).where(User.tenant_id == tenant_id)
    await db.execute(delete(AuthSession).where(AuthSession.user_id.in_(members)))


async def _log_in_tenant(db: AsyncSession, tenant_id: uuid.UUID, event: str, **details: Any) -> None:
    await record_security_event(
        db=db,
        tenant_id=tenant_id,
        user_id=None,
        event_type=event,
        severity="HIGH",
        details={"by": "platform admin", **details},
        department_ids=[],
    )


async def offboard(
    auth: PlatformAuth,
    tenant_id: uuid.UUID,
    choice: str,
    keep_until: date | None,
    reason: str,
    confirm_name: str,
) -> Tenant:
    """Record the decision, stop sign-in and queue the work. A later decision replaces an earlier one."""
    async with identity_session() as db:
        tenant = await _tenant(db, tenant_id)
        if confirm_name != tenant.name:
            raise Invalid("Type the organisation's name exactly to confirm.")
        now = utcnow()
        if choice == "keep_until":
            if keep_until is None or keep_until <= now.date():
                raise Invalid("Choose a future date.")
        elif keep_until is not None:
            raise Invalid("A date is only used with the choice to keep data until then.")
        tenant.status = "offboarded"
        tenant.offboarding_choice = choice
        tenant.keep_until = keep_until
        tenant.decided_by, tenant.decided_at = auth.id, now
        await _end_sessions(db, tenant_id)
        payload = {"tenant_id": str(tenant_id), "decided_at": now.isoformat()}
        if choice == "export_then_delete":
            await enqueue_job(db, None, "export", payload)
        else:
            run_after = now if keep_until is None else _start_of_day(keep_until + timedelta(days=1))
            await enqueue_job(db, None, "offboard_delete", payload, run_after=run_after)
        await _log_in_tenant(db, tenant_id, "OFFBOARDING_STARTED", choice=choice)
        log_platform_event(db, "ORGANISATION_OFFBOARDED", auth.id, auth.email, tenant, choice, reason)
        await db.commit()
        return tenant


def _start_of_day(day: date):
    return utcnow().replace(
        year=day.year, month=day.month, day=day.day, hour=0, minute=0, second=0, microsecond=0
    )


async def organisation_users(tenant_id: uuid.UUID) -> dict[str, Any]:
    async with identity_session() as db:
        if await db.get(Tenant, tenant_id) is None:
            raise NotFound("Organisation not found.")
        departments = await db.scalars(
            select(Department).where(Department.tenant_id == tenant_id).order_by(Department.name)
        )
        return {
            "users": await membership.list_users(db, tenant_id, limit=1000),
            "departments": list(departments),
        }


async def set_grants(
    auth: PlatformAuth, tenant_id: uuid.UUID, user_id: uuid.UUID, grants: GrantSet
) -> dict[str, Any]:
    async with identity_session() as db:
        tenant = await _tenant(db, tenant_id)
        person = await membership.set_grants(db, tenant_id, user_id, grants, None)
        log_platform_event(db, "GRANTS_CHANGED", auth.id, auth.email, tenant)
        await db.commit()
        return person


# ---------------------------------------------------------------- cap and usage


async def set_cap(auth: PlatformAuth, monthly_usd: Decimal) -> None:
    async with identity_session() as db:
        row = await db.get_one(PlatformSetting, 1, with_for_update=True)
        reason = f"{row.monthly_cap_usd:f} to {monthly_usd:f} USD"
        row.monthly_cap_usd = monthly_usd
        log_platform_event(db, "PLATFORM_CAP_CHANGED", auth.id, auth.email, reason=reason)
        await db.commit()


async def usage() -> dict[str, Any]:
    from app.services.spend import get_spend_summary

    async with identity_session() as db:
        return await get_spend_summary(db, None)


# ---------------------------------------------------------------- access requests


def _request_view(request: AccessRequest, tenant_name: str) -> dict[str, Any]:
    expired = request.status == "approved" and request.expires_at and request.expires_at <= utcnow()
    return {
        "id": request.id,
        "tenant_id": request.tenant_id,
        "tenant_name": tenant_name,
        "requested_by": request.platform_admin_email,
        "reason": request.reason,
        "status": "expired" if expired else request.status,
        "expires_at": request.expires_at,
        "created_at": request.created_at,
    }


async def request_access(auth: PlatformAuth, tenant_id: uuid.UUID, reason: str) -> dict[str, Any]:
    async with identity_session() as db:
        tenant = await _tenant(db, tenant_id)
        request = AccessRequest(
            tenant_id=tenant_id, platform_admin_id=auth.id, platform_admin_email=auth.email, reason=reason
        )
        db.add(request)
        await db.flush()
        await _log_in_tenant(db, tenant_id, "PLATFORM_ACCESS_REQUESTED", request_id=request.id)
        log_platform_event(db, "ACCESS_REQUESTED", auth.id, auth.email, tenant, reason=reason)
        await db.commit()
        return _request_view(request, tenant.name)


async def list_my_requests(auth: PlatformAuth, limit: int, offset: int) -> list[dict[str, Any]]:
    async with identity_session() as db:
        rows = await db.execute(
            select(AccessRequest, Tenant.name)
            .join(Tenant, Tenant.id == AccessRequest.tenant_id)
            .where(AccessRequest.platform_admin_id == auth.id)
            .order_by(AccessRequest.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return [_request_view(request, name) for request, name in rows]


async def list_requests_for_organisation(
    db: AsyncSession, auth: AuthContext, limit: int, offset: int
) -> list[dict[str, Any]]:
    rows = await db.execute(
        select(AccessRequest, Tenant.name)
        .join(Tenant, Tenant.id == AccessRequest.tenant_id)
        .where(AccessRequest.tenant_id == auth.tenant_id)
        .order_by(AccessRequest.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return [_request_view(request, name) for request, name in rows]


async def decide_request(
    db: AsyncSession, auth: AuthContext, request_id: uuid.UUID, approve: bool, expires_at
) -> dict[str, Any]:
    """Only an organisation-wide Admin decides, and chooses how long access lasts."""
    request = await db.scalar(
        select(AccessRequest)
        .where(AccessRequest.id == request_id, AccessRequest.tenant_id == auth.tenant_id)
        .with_for_update()
    )
    if request is None:
        raise NotFound("Request not found.")
    # An approval can be ended early by denying the request afterwards.
    if request.status == "denied" or (request.status == "approved" and approve):
        raise Conflict("This request is already decided.")
    if approve:
        now = utcnow()
        if expires_at is None or expires_at.tzinfo is None or not now < expires_at <= now + MAX_ACCESS:
            raise Invalid("Choose when access ends, at most 30 days from now.")
        request.status, request.expires_at = "approved", expires_at
    else:
        request.status, request.expires_at = "denied", None
    request.approver_id = auth.user_id
    await record_security_event(
        db=db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        event_type="PLATFORM_ACCESS_APPROVED" if approve else "PLATFORM_ACCESS_DENIED",
        severity="HIGH",
        details={"request_id": request.id, "expires_at": request.expires_at},
        department_ids=[],
    )
    name = await db.scalar(select(Tenant.name).where(Tenant.id == auth.tenant_id))
    view = _request_view(request, name)
    await db.commit()
    return view


# ---------------------------------------------------------------- content, only while approved


async def _log_content_access(auth: PlatformAuth, tenant_id: uuid.UUID, kind: str) -> None:
    """Logged before anything is read, in the organisation's log and in the platform's."""
    async with identity_session() as db:
        tenant = await _tenant(db, tenant_id)
        approved = await db.scalar(
            select(AccessRequest.id)
            .where(
                AccessRequest.tenant_id == tenant_id,
                AccessRequest.platform_admin_id == auth.id,
                AccessRequest.status == "approved",
                AccessRequest.expires_at > utcnow(),
            )
            .limit(1)
        )
        event = "PLATFORM_CONTENT_VIEWED" if approved else "PLATFORM_CONTENT_DENIED"
        await _log_in_tenant(db, tenant_id, event, content=kind, platform_admin_id=auth.id)
        log_platform_event(db, event, auth.id, auth.email, tenant, reason=kind)
        await db.commit()
    if not approved:
        raise Forbidden("An organisation-wide Admin must approve access first.")


async def view_documents(
    auth: PlatformAuth, tenant_id: uuid.UUID, limit: int, offset: int
) -> list[dict[str, Any]]:
    await _log_content_access(auth, tenant_id, "documents")
    async with platform_access_session(tenant_id, auth.id) as db:
        rows = await db.execute(
            select(PolicyDocument, Category.name, Department.name)
            .join(Category, Category.id == PolicyDocument.category_id)
            .outerjoin(Department, Department.id == PolicyDocument.department_id)
            .where(PolicyDocument.tenant_id == tenant_id, PolicyDocument.is_current)
            .order_by(PolicyDocument.created_at.desc(), PolicyDocument.id)
            .limit(limit)
            .offset(offset)
        )
        return [
            {
                "id": d.id,
                "document_group_id": d.document_group_id,
                "title": d.title,
                "version": d.version,
                "category_id": d.category_id,
                "category_name": category,
                "department_id": d.department_id,
                "department_name": department,
                "access_level": d.access_level,
                "status": d.status,
                "scan_status": d.scan_status,
                "error": d.status_reason,
                "file_sha256": d.file_sha256,
                "created_at": d.created_at,
            }
            for d, category, department in rows
        ]


async def view_conversations(
    auth: PlatformAuth, tenant_id: uuid.UUID, limit: int, offset: int
) -> list[dict[str, Any]]:
    await _log_content_access(auth, tenant_id, "conversations")
    async with platform_access_session(tenant_id, auth.id) as db:
        conversations = list(
            await db.scalars(
                select(Conversation)
                .where(Conversation.tenant_id == tenant_id)
                .order_by(Conversation.created_at.desc(), Conversation.id)
                .limit(limit)
                .offset(offset)
            )
        )
        messages: dict[uuid.UUID, list[Message]] = {}
        for message in await db.scalars(
            select(Message)
            .where(Message.conversation_id.in_([c.id for c in conversations]))
            .order_by(Message.created_at, Message.id)
        ):
            messages.setdefault(message.conversation_id, []).append(message)
    async with identity_session() as db:
        emails = await emails_of_users(db, {c.user_id for c in conversations})
    return [
        {
            "id": c.id,
            "title": c.title,
            "created_at": c.created_at,
            "user_email": emails.get(c.user_id, ""),
            "messages": messages.get(c.id, []),
        }
        for c in conversations
    ]
