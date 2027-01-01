"""Reading the audit log. Writing it is in audit_proof.py."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import AuthContext
from app.db.models import Department, SecurityAuditLog
from app.db.session import as_identity
from app.services.identity import emails_of_users


async def list_entries(
    db: AsyncSession,
    auth: AuthContext,
    limit: int,
    offset: int,
    event: str | None,
    severity: str | None,
    date_from: date | None,
    date_to: date | None,
) -> list[dict[str, Any]]:
    """Entries of the person's departments. Row security applies the same rule again.

    Entries without a department are for organisation-wide Admins only, never for Analysts.
    """
    log = SecurityAuditLog
    query = select(log).where(log.tenant_id == auth.tenant_id)
    if not auth.is_org_admin:
        query = query.where(func.cardinality(log.department_ids) > 0)
        if not auth.all_departments:
            query = query.where(log.department_ids.overlap(list(auth.departments)))
    if event:
        query = query.where(log.event_type == event)
    if severity:
        query = query.where(log.severity == severity)
    if date_from:
        query = query.where(log.created_at >= datetime.combine(date_from, time.min, UTC))
    if date_to:
        query = query.where(log.created_at < datetime.combine(date_to, time.min, UTC) + timedelta(days=1))
    entries = list(await db.scalars(query.order_by(log.seq.desc()).limit(limit).offset(offset)))
    names = {d.id: d.name for d in await db.scalars(select(Department))}
    async with as_identity(db):
        emails = await emails_of_users(db, {e.user_id for e in entries})
    return [
        {
            "id": e.id,
            "event_type": e.event_type,
            "severity": e.severity,
            "user_email": emails.get(e.user_id),
            "departments": sorted(names[d] for d in e.department_ids if d in names),
            "playbook_used": e.playbook_used,
            "model_routed": e.model_routed,
            "tools_invoked": e.tools_invoked,
            "proof_hash": e.proof_hash,
            "details": e.details,
            "created_at": e.created_at,
        }
        for e in entries
    ]
