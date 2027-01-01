"""Security incidents: drafts, confirmation by button, list and status (design sections 10 and 24)."""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limiter import INCIDENT_DRAFTS_PER_HOUR, enforce_limit
from app.core.security import AuthContext
from app.db.models import Department, SecurityIncident, utcnow
from app.db.session import as_identity
from app.services.audit_proof import record_security_event
from app.services.errors import Conflict, Forbidden, Invalid, NotFound
from app.services.organisation import load_output_policy, load_tenant_settings
from app.worker.queue import enqueue_job

DRAFT_MINUTES = 30
SEVERITIES = ("LOW", "MEDIUM", "HIGH")
NEXT_STATUS = {"open": {"acknowledged", "closed"}, "acknowledged": {"open", "closed"}, "closed": {"open"}}


async def create_draft(db: AsyncSession, auth: AuthContext, summary: str, severity: str) -> dict[str, Any]:
    """Prepare a draft. Nothing is reported and nobody is emailed until the person presses Confirm."""
    from app.guardrails.output_guard import sanitize_model_output

    settings = await load_tenant_settings(db, auth.tenant_id)
    if auth.role not in settings.incident_roles:
        raise PermissionError("Your role may not report security incidents.")
    summary = summary.strip()
    if not 1 <= len(summary) <= 2000:
        raise Invalid("The summary must have 1 to 2000 characters.")
    if severity not in SEVERITIES:
        raise Invalid("Severity must be LOW, MEDIUM or HIGH.")
    safe_summary = sanitize_model_output(
        summary, auth.tenant_id, await load_output_policy(db, auth.tenant_id)
    )[0][:2000]
    now = utcnow()
    existing = await db.scalar(
        select(SecurityIncident).where(
            SecurityIncident.reporter_id == auth.user_id,
            SecurityIncident.status == "draft",
            SecurityIncident.summary == safe_summary,
            SecurityIncident.severity == severity,
            SecurityIncident.draft_expires_at > now,
        )
    )
    if existing:
        return _draft(existing)
    await enforce_limit(f"incident:{auth.user_id}", INCIDENT_DRAFTS_PER_HOUR, 3600)
    incident = SecurityIncident(
        tenant_id=auth.tenant_id,
        department_id=auth.primary_department_id,
        reporter_id=auth.user_id,
        summary=safe_summary,
        severity=severity,
        draft_expires_at=now + timedelta(minutes=DRAFT_MINUTES),
    )
    db.add(incident)
    await db.flush()
    await enqueue_job(
        db,
        auth.tenant_id,
        "draft_expiry",
        {"incident_id": str(incident.id)},
        run_after=incident.draft_expires_at,
        dedupe_key=f"draft_expiry:{incident.id}",
    )
    return _draft(incident)


def _draft(incident: SecurityIncident) -> dict[str, Any]:
    return {
        "id": str(incident.id),
        "summary": incident.summary,
        "severity": incident.severity,
        "expires_at": incident.draft_expires_at.isoformat(),
    }


async def _own_draft(db: AsyncSession, auth: AuthContext, incident_id: uuid.UUID) -> SecurityIncident:
    incident = await db.scalar(
        select(SecurityIncident)
        .where(SecurityIncident.id == incident_id, SecurityIncident.reporter_id == auth.user_id)
        .with_for_update()
    )
    if incident is None:
        raise NotFound("Incident not found.")
    return incident


async def confirm(db: AsyncSession, auth: AuthContext, incident_id: uuid.UUID) -> dict[str, Any]:
    """Create the incident and queue one email. A second press changes and sends nothing."""
    incident = await _own_draft(db, auth, incident_id)
    if incident.status != "draft":
        return (await _as_rows(db, [incident]))[0]
    if auth.role not in (await load_tenant_settings(db, auth.tenant_id)).incident_roles:
        raise Forbidden("Your role may not report security incidents.")
    now = utcnow()
    if incident.draft_expires_at is None or incident.draft_expires_at <= now:
        raise Conflict("This draft has expired. Please prepare it again.")
    incident.status = "open"
    incident.confirmed_at = now
    incident.draft_expires_at = None
    incident.email_status = "queued"
    await enqueue_job(
        db,
        auth.tenant_id,
        "email",
        {"kind": "incident", "incident_id": str(incident.id)},
        dedupe_key=f"incident_email:{incident.id}",
    )
    await record_security_event(
        db=db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        event_type="INCIDENT_CONFIRMED",
        severity=incident.severity,
        details={"incident_id": incident.id},
        department_ids=[incident.department_id] if incident.department_id else [],
    )
    await db.flush()
    row = (await _as_rows(db, [incident]))[0]
    await db.commit()
    return row


async def cancel(db: AsyncSession, auth: AuthContext, incident_id: uuid.UUID) -> None:
    incident = await _own_draft(db, auth, incident_id)
    if incident.status != "draft":
        raise Conflict("This incident is already confirmed.")
    await db.delete(incident)
    await db.commit()


async def list_incidents(
    db: AsyncSession, auth: AuthContext, limit: int, offset: int, status: str | None, severity: str | None
) -> list[dict[str, Any]]:
    """Confirmed incidents in the person's departments. Row security applies the department filter too."""
    query = select(SecurityIncident).where(
        SecurityIncident.tenant_id == auth.tenant_id, SecurityIncident.status != "draft", _in_scope(auth)
    )
    if status:
        query = query.where(SecurityIncident.status == status)
    if severity:
        query = query.where(SecurityIncident.severity == severity)
    query = (
        query.order_by(SecurityIncident.created_at.desc(), SecurityIncident.id).limit(limit).offset(offset)
    )
    return await _as_rows(db, list(await db.scalars(query)))


def _in_scope(auth: AuthContext):
    """Incidents without a department are for organisation-wide Admins only."""
    if auth.is_org_admin:
        return SecurityIncident.tenant_id == auth.tenant_id
    if auth.all_departments:
        return SecurityIncident.department_id.is_not(None)
    return SecurityIncident.department_id.in_(auth.departments)


async def set_status(
    db: AsyncSession, auth: AuthContext, incident_id: uuid.UUID, status: str
) -> dict[str, Any]:
    incident = await db.scalar(
        select(SecurityIncident)
        .where(SecurityIncident.id == incident_id, SecurityIncident.status != "draft", _in_scope(auth))
        .with_for_update()
    )
    if incident is None:
        raise NotFound("Incident not found.")
    if status != incident.status:
        if status not in NEXT_STATUS[incident.status]:
            raise Conflict(f"An incident cannot change from {incident.status} to {status}.")
        previous, incident.status = incident.status, status
        await record_security_event(
            db=db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            event_type="INCIDENT_STATUS_CHANGED",
            details={"incident_id": incident.id, "from": previous, "to": status},
            department_ids=[incident.department_id] if incident.department_id else [],
        )
    row = (await _as_rows(db, [incident]))[0]
    await db.commit()
    return row


async def expire_draft(db: AsyncSession, incident_id: uuid.UUID) -> None:
    incident = await db.get(SecurityIncident, incident_id, with_for_update=True)
    if incident and incident.status == "draft" and incident.draft_expires_at <= utcnow():
        await db.delete(incident)


async def set_email_status(db: AsyncSession, incident_id: uuid.UUID, status: str) -> None:
    await db.execute(
        update(SecurityIncident).where(SecurityIncident.id == incident_id).values(email_status=status)
    )


async def _as_rows(db: AsyncSession, incidents: list[SecurityIncident]) -> list[dict[str, Any]]:
    from app.services.identity import emails_of_users

    departments = {
        d.id: d.name
        for d in await db.scalars(
            select(Department).where(
                Department.id.in_({i.department_id for i in incidents if i.department_id})
            )
        )
    }
    async with as_identity(db):
        emails = await emails_of_users(db, {i.reporter_id for i in incidents})
    return [
        {
            "id": i.id,
            "summary": i.summary,
            "severity": i.severity,
            "status": i.status,
            "department_id": i.department_id,
            "department_name": departments.get(i.department_id),
            "reporter_email": emails.get(i.reporter_id),
            "email_status": i.email_status,
            "created_at": i.created_at,
            "confirmed_at": i.confirmed_at,
        }
        for i in incidents
    ]
