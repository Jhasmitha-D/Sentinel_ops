"""Platform admin sign-in. Separate accounts, a separate cookie, and MFA every time."""

import asyncio
import uuid
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limiter import enforce_login_rate
from app.core.security import (
    PLATFORM_COOKIE,
    decrypt_secret,
    encrypt_secret,
    hash_token,
    new_token,
    not_signed_in,
    verify_password,
)
from app.db.models import AuthSession, LoginChallenge, PlatformAdmin, PlatformAuditLog, Tenant, utcnow
from app.db.session import identity_session
from app.services import mfa
from app.services.errors import Conflict, NotSignedIn
from app.services.identity import CHALLENGE_ATTEMPTS, CHALLENGE_LIFE, CODE_FAILED, SIGN_IN_FAILED

LOCK_ATTEMPTS = 5
LOCK_TIME = timedelta(minutes=15)
SESSION_IDLE = timedelta(minutes=30)
SESSION_ABSOLUTE = timedelta(hours=12)


@dataclass(frozen=True)
class PlatformAuth:
    id: uuid.UUID
    email: str
    session_id: uuid.UUID


def log_platform_event(
    db: AsyncSession,
    action: str,
    admin_id: uuid.UUID | None = None,
    admin_email: str | None = None,
    tenant: Tenant | None = None,
    choice: str | None = None,
    reason: str | None = None,
) -> None:
    """Holds no organisation content, and stays after the organisation is deleted."""
    db.add(
        PlatformAuditLog(
            platform_admin_id=admin_id,
            platform_admin_email=admin_email,
            action=action,
            tenant_id=tenant.id if tenant else None,
            tenant_name=tenant.name if tenant else None,
            choice=choice,
            reason=reason,
        )
    )


def _locked(admin: PlatformAdmin) -> bool:
    return admin.locked_until is not None and admin.locked_until > utcnow()


async def _fail(db: AsyncSession, admin: PlatformAdmin, action: str, message: str) -> NotSignedIn:
    admin.failed_login_count += 1
    if admin.failed_login_count >= LOCK_ATTEMPTS:
        admin.failed_login_count = 0
        admin.locked_until = utcnow() + LOCK_TIME
    log_platform_event(db, action, admin.id, admin.email)
    await db.commit()
    return NotSignedIn(message)


async def login(email: str, password: str, address: str) -> tuple[str, str]:
    """Returns the next step (mfa_required or mfa_setup_required) and its challenge."""
    await enforce_login_rate(f"platform:{address}", f"platform:{email}")
    async with identity_session() as db:
        admin = await db.scalar(select(PlatformAdmin).where(PlatformAdmin.email == email).with_for_update())
        correct = await asyncio.to_thread(verify_password, password, admin and admin.hashed_password)
        if admin is None or _locked(admin):
            raise NotSignedIn(SIGN_IN_FAILED)
        if not correct:
            raise await _fail(db, admin, "PLATFORM_LOGIN_FAILED", SIGN_IN_FAILED)
        token = new_token()
        db.add(
            LoginChallenge(
                platform_admin_id=admin.id,
                purpose="mfa" if admin.mfa_secret else "mfa_setup",
                token_hash=hash_token(token),
                expires_at=utcnow() + CHALLENGE_LIFE,
            )
        )
        status = "mfa_required" if admin.mfa_secret else "mfa_setup_required"
        await db.commit()
        return status, token


async def _open(db: AsyncSession, token: str, purpose: str) -> tuple[LoginChallenge, PlatformAdmin]:
    challenge = await db.scalar(
        select(LoginChallenge)
        .where(
            LoginChallenge.token_hash == hash_token(token),
            LoginChallenge.platform_admin_id.is_not(None),
            LoginChallenge.purpose == purpose,
            LoginChallenge.used_at.is_(None),
            LoginChallenge.expires_at > utcnow(),
            LoginChallenge.attempts < CHALLENGE_ATTEMPTS,
        )
        .with_for_update()
    )
    if challenge is None:
        raise NotSignedIn("This sign-in has expired. Please start again.")
    admin = await db.get_one(PlatformAdmin, challenge.platform_admin_id, with_for_update=True)
    if _locked(admin):
        raise NotSignedIn(SIGN_IN_FAILED)
    return challenge, admin


async def _complete(db: AsyncSession, challenge: LoginChallenge, admin: PlatformAdmin) -> str:
    now = utcnow()
    challenge.used_at = now
    admin.failed_login_count, admin.locked_until = 0, None
    token = new_token()
    db.add(
        AuthSession(
            platform_admin_id=admin.id,
            token_hash=hash_token(token),
            expires_at=now + SESSION_IDLE,
            absolute_expires_at=now + SESSION_ABSOLUTE,
        )
    )
    log_platform_event(db, "PLATFORM_LOGIN", admin.id, admin.email)
    await db.commit()
    return token


async def verify(token: str, code: str) -> str:
    """Returns the session cookie value."""
    async with identity_session() as db:
        challenge, admin = await _open(db, token, "mfa")
        step = mfa.matching_step(decrypt_secret(admin.mfa_secret), code, admin.mfa_last_step)
        recovery = mfa.hash_recovery_code(code)
        if step is not None:
            admin.mfa_last_step = step
        elif recovery in admin.recovery_code_hashes:
            admin.recovery_code_hashes = [h for h in admin.recovery_code_hashes if h != recovery]
        else:
            challenge.attempts += 1
            raise await _fail(db, admin, "PLATFORM_MFA_FAILED", CODE_FAILED)
        return await _complete(db, challenge, admin)


async def start_setup(token: str) -> tuple[str, str]:
    async with identity_session() as db:
        challenge, admin = await _open(db, token, "mfa_setup")
        if admin.mfa_secret:
            raise Conflict("MFA is already set up.")
        secret = mfa.new_secret()
        challenge.pending_secret = encrypt_secret(secret)
        await db.commit()
        return secret, mfa.otpauth_uri(secret, admin.email)


async def finish_setup(token: str, code: str) -> tuple[str, list[str]]:
    """Returns the session cookie value and the recovery codes, shown once."""
    async with identity_session() as db:
        challenge, admin = await _open(db, token, "mfa_setup")
        if admin.mfa_secret or not challenge.pending_secret:
            raise Conflict("Start the MFA setup again.")
        step = mfa.matching_step(decrypt_secret(challenge.pending_secret), code, None)
        if step is None:
            challenge.attempts += 1
            raise await _fail(db, admin, "PLATFORM_MFA_FAILED", CODE_FAILED)
        codes, hashes = mfa.new_recovery_codes()
        admin.mfa_secret, admin.mfa_last_step = challenge.pending_secret, step
        admin.recovery_code_hashes, challenge.pending_secret = hashes, None
        return await _complete(db, challenge, admin), codes


async def get_platform_auth(request: Request) -> PlatformAuth:
    """Each request extends the session, up to its absolute end."""
    token = request.cookies.get(PLATFORM_COOKIE)
    if not token:
        raise not_signed_in()
    now = utcnow()
    async with identity_session() as db:
        row = (
            await db.execute(
                select(AuthSession, PlatformAdmin.email)
                .join(PlatformAdmin, PlatformAdmin.id == AuthSession.platform_admin_id)
                .where(
                    AuthSession.token_hash == hash_token(token),
                    AuthSession.revoked_at.is_(None),
                    AuthSession.expires_at > now,
                )
            )
        ).one_or_none()
        if row is None:
            raise not_signed_in()
        session, email = row
        if session.expires_at < now + SESSION_IDLE - timedelta(minutes=1):
            session.expires_at = min(now + SESSION_IDLE, session.absolute_expires_at)
            await db.commit()
        return PlatformAuth(session.platform_admin_id, email, session.id)


async def logout(auth: PlatformAuth) -> None:
    async with identity_session() as db:
        await db.execute(
            update(AuthSession).where(AuthSession.id == auth.session_id).values(revoked_at=utcnow())
        )
        await db.commit()
