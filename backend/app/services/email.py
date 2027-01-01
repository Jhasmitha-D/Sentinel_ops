"""Email through the owner's SMTP server (design section 14)."""

import asyncio
import logging
import smtplib
import ssl
import uuid
from email.message import EmailMessage
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import hash_token, new_token
from app.db.models import Account, Department, Invite, ResetToken, SecurityIncident, Tenant, User, utcnow
from app.services.audit_proof import record_security_event
from app.services.organisation import load_output_policy, load_tenant_settings
from app.worker.errors import PermanentFailure

logger = logging.getLogger("sentinel.email")
TIMEOUT_SECONDS = 20


def _send(recipients: list[str], subject: str, body: str) -> None:
    settings = get_settings()
    if not settings.smtp_host or not settings.smtp_from:
        raise PermanentFailure("Email is not configured.")
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = ", ".join(recipients)
    message["Subject"] = " ".join(subject.split())
    message.set_content(body)
    context = ssl.create_default_context()
    if settings.smtp_port == 465:
        server: smtplib.SMTP = smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_SECONDS, context=context
        )
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_SECONDS)
    with server:
        if settings.smtp_port != 465:
            server.ehlo()
            # Only the local test mail server may be used without TLS.
            if server.has_extn("starttls") or settings.app_env != "development":
                server.starttls(context=context)
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(message)


async def send(recipients: list[str], subject: str, body: str) -> None:
    await asyncio.to_thread(_send, recipients, subject, body)


async def deliver(db: AsyncSession, payload: dict[str, Any]) -> None:
    kinds = {
        "invite": _send_invite,
        "reset": _send_reset,
        "export_ready": _send_export_ready,
        "incident": _send_incident,
    }
    if payload.get("kind") not in kinds:
        raise PermanentFailure("Unknown email kind.")
    await kinds[payload["kind"]](db, payload)


async def _send_invite(db: AsyncSession, payload: dict[str, Any]) -> None:
    invite = await db.get(Invite, uuid.UUID(payload["invite_id"]), with_for_update=True)
    if invite is None or invite.used_at or invite.expires_at <= utcnow():
        return
    name = await db.scalar(select(Tenant.name).where(Tenant.id == invite.tenant_id))
    email = await db.scalar(
        select(Account.email).join(User, User.account_id == Account.id).where(User.id == invite.user_id)
    )
    token = new_token()
    invite.token_hash = hash_token(token)
    # Saved first, so the link works as soon as the email arrives. A retry makes a new link.
    await db.commit()
    await send(
        [email],
        f"You are invited to {name} on SentinelOps AI",
        f"You are invited to join {name} on SentinelOps AI.\n\n"
        f"Accept the invitation: {get_settings().frontend_url}/accept-invite?token={token}\n\n"
        "If you already use SentinelOps AI, enter your existing password. Otherwise choose a password of"
        " at least 12 characters. The link works once and expires 72 hours after the invitation.\n",
    )


async def _send_reset(db: AsyncSession, payload: dict[str, Any]) -> None:
    reset = await db.get(ResetToken, uuid.UUID(payload["reset_id"]), with_for_update=True)
    if reset is None or reset.used_at or reset.expires_at <= utcnow():
        return
    email = await db.scalar(select(Account.email).where(Account.id == reset.account_id))
    token = new_token()
    reset.token_hash = hash_token(token)
    await db.commit()
    await send(
        [email],
        "Reset your SentinelOps AI password",
        "Someone asked to reset the password of your SentinelOps AI account.\n\n"
        f"Choose a new password: {get_settings().frontend_url}/reset-password?token={token}\n\n"
        "The link works once and expires after 30 minutes. The new password applies to every organisation"
        " you belong to and signs you out everywhere. If you did not ask for this, ignore this email.\n",
    )


async def _send_export_ready(db: AsyncSession, payload: dict[str, Any]) -> None:
    tenant = await db.get(Tenant, uuid.UUID(payload["tenant_id"]))
    if tenant is None or not tenant.export_key:
        return
    recipients = list(
        await db.scalars(
            select(Account.email)
            .join(User, User.account_id == Account.id)
            .where(
                User.tenant_id == tenant.id,
                User.role == "admin",
                User.all_departments,
                User.status == "active",
            )
        )
    )
    if not recipients:
        raise PermanentFailure("The organisation has no active Admin.")
    await send(
        recipients,
        f"The data export of {tenant.name} is ready",
        f"The data export of {tenant.name} is ready. Sign in to download it: {get_settings().frontend_url}\n\n"
        f"The data is deleted on {payload['delete_on']}.\n",
    )


async def _send_incident(db: AsyncSession, payload: dict[str, Any]) -> None:
    from app.guardrails.output_guard import sanitize_model_output

    incident = await db.get(SecurityIncident, uuid.UUID(payload["incident_id"]), with_for_update=True)
    if incident is None or incident.status == "draft" or incident.email_status == "sent":
        return
    settings = await load_tenant_settings(db, incident.tenant_id)
    if not settings.security_emails:
        raise PermanentFailure("No security team email is set.")
    department = (
        await db.scalar(select(Department.name).where(Department.id == incident.department_id))
        if incident.department_id
        else None
    )
    policy = await load_output_policy(db, incident.tenant_id)
    summary, _ = sanitize_model_output(incident.summary, incident.tenant_id, policy)
    await send(
        settings.security_emails,
        f"Security incident reported: {incident.severity}",
        f"Severity: {incident.severity}\nDepartment: {department or 'Not set'}\n"
        f"Reported: {incident.confirmed_at:%d %B %Y %H:%M} UTC\nReference: {incident.id}\n\n{summary}\n\n"
        f"Open SentinelOps AI to follow up: {get_settings().frontend_url}\n",
    )
    incident.email_status = "sent"


async def record_failure(db: AsyncSession, payload: dict[str, Any]) -> None:
    """Make the failure visible to Admins, in the audit log and on the incident."""
    kind = payload.get("kind")
    if kind == "incident":
        incident = await db.get(SecurityIncident, uuid.UUID(payload["incident_id"]))
        if incident is None:
            return
        incident.email_status = "failed"
        tenant_id, departments = (
            incident.tenant_id,
            [incident.department_id] if incident.department_id else [],
        )
        details = {"kind": kind, "incident_id": incident.id}
    elif kind == "invite":
        invite = await db.get(Invite, uuid.UUID(payload["invite_id"]))
        if invite is None:
            return
        tenant_id, departments = invite.tenant_id, []
        details = {"kind": kind, "user_id": invite.user_id}
    else:
        logger.error("Email of kind %s could not be sent", kind)
        return
    await record_security_event(
        db=db,
        tenant_id=tenant_id,
        user_id=None,
        event_type="EMAIL_FAILED",
        severity="HIGH" if kind == "incident" else "MEDIUM",
        details=details,
        department_ids=departments,
    )
