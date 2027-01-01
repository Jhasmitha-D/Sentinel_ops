"""Retention: logs and chats per organisation, and clean-up of short-lived records."""

import logging
import uuid
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    AuditCheckpoint,
    AuthSession,
    Conversation,
    Invite,
    Job,
    LoginChallenge,
    RateEvent,
    ResetToken,
    SecurityAuditLog,
    utcnow,
)
from app.services.audit_proof import checkpoint_signature, record_security_event, verify_chain
from app.services.organisation import load_tenant_settings

logger = logging.getLogger("sentinel.retention")


async def apply_to_organisation(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """Needs system_session. Log and chat retention are separate settings."""
    settings = await load_tenant_settings(db, tenant_id)
    now = utcnow()
    await db.execute(
        delete(Conversation).where(
            Conversation.tenant_id == tenant_id,
            Conversation.updated_at < now - timedelta(days=settings.chat_retention_days),
        )
    )
    check = await verify_chain(db, tenant_id)
    if not check.valid:
        # Keep everything as evidence and raise the alarm.
        logger.error("Audit chain of organisation %s is broken at entry %s", tenant_id, check.seq)
        await record_security_event(
            db=db,
            tenant_id=tenant_id,
            user_id=None,
            event_type="AUDIT_CHAIN_BROKEN",
            severity="HIGH",
            details={"problem": check.problem, "entry": check.seq},
        )
        return
    await expire_audit_entries(db, tenant_id, settings.log_retention_days)


async def expire_audit_entries(db: AsyncSession, tenant_id: uuid.UUID, days: int) -> int:
    """Delete the oldest entries and sign a checkpoint, so the rest of the chain can still be checked."""
    last_seq = await db.scalar(
        select(func.max(SecurityAuditLog.seq)).where(
            SecurityAuditLog.tenant_id == tenant_id,
            SecurityAuditLog.created_at < utcnow() - timedelta(days=days),
        )
    )
    if last_seq is None:
        return 0
    last_hash = await db.scalar(
        select(SecurityAuditLog.proof_hash).where(
            SecurityAuditLog.tenant_id == tenant_id, SecurityAuditLog.seq == last_seq
        )
    )
    removed = await db.execute(
        delete(SecurityAuditLog).where(
            SecurityAuditLog.tenant_id == tenant_id, SecurityAuditLog.seq <= last_seq
        )
    )
    await db.execute(delete(AuditCheckpoint).where(AuditCheckpoint.tenant_id == tenant_id))
    db.add(
        AuditCheckpoint(
            tenant_id=tenant_id,
            last_seq=last_seq,
            last_hash=last_hash,
            removed_count=removed.rowcount,
            signature=checkpoint_signature(tenant_id, last_seq, last_hash),
        )
    )
    await db.flush()
    return removed.rowcount


async def clean_platform(db: AsyncSession) -> None:
    """Needs identity_session."""
    now = utcnow()
    day, month = now - timedelta(days=1), now - timedelta(days=30)
    for statement in (
        delete(RateEvent).where(RateEvent.created_at < day),
        delete(LoginChallenge).where(LoginChallenge.expires_at < day),
        delete(AuthSession).where((AuthSession.expires_at < day) | (AuthSession.revoked_at < day)),
        delete(ResetToken).where(ResetToken.expires_at < month),
        delete(Invite).where(Invite.expires_at < month, Invite.used_at.is_not(None)),
        delete(Job).where(Job.status == "done", Job.updated_at < now - timedelta(days=7)),
        delete(Job).where(Job.status == "failed", Job.updated_at < now - timedelta(days=90)),
    ):
        await db.execute(statement)
