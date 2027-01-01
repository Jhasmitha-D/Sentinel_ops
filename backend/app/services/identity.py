"""Sign-in for organisation users (design section 6.1).

The order is fixed: prove identity against the shared account, choose the organisation, then MFA by
that organisation's rule. Every failure gives the same message, so nobody can learn which emails exist.
"""

import asyncio
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rate_limiter import enforce_limit, enforce_login_rate
from app.core.security import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    ROLE_PLAYBOOK_ALLOWLIST,
    ROLE_RANKS,
    ROLE_TOOLBOX_ALLOWLIST,
    AuthContext,
    create_access_token,
    decrypt_secret,
    encrypt_secret,
    hash_password,
    hash_token,
    new_token,
    verify_password,
)
from app.db.models import (
    Account,
    AuthSession,
    Department,
    Invite,
    LoginChallenge,
    ResetToken,
    Tenant,
    TenantSetting,
    User,
    UserDepartment,
    utcnow,
)
from app.db.session import identity_session
from app.services import mfa
from app.services.audit_proof import record_security_event
from app.services.errors import Conflict, Invalid, NotSignedIn
from app.services.organisation import TenantSettings
from app.worker.queue import enqueue_job

SESSION_IDLE = timedelta(hours=12)
SESSION_ABSOLUTE = timedelta(days=7)
REFRESH_GRACE = timedelta(seconds=30)
CHALLENGE_LIFE = timedelta(minutes=10)
CHALLENGE_ATTEMPTS = 5
RESET_LIFE = timedelta(minutes=30)
RESETS_PER_HOUR = 5

SIGN_IN_FAILED = "The email or password is incorrect, or the account is locked."
CODE_FAILED = "The code is incorrect or has expired."
LINK_FAILED = "This link or password is not valid. Ask for a new link if it has expired."


@dataclass(frozen=True)
class SessionCookies:
    access: str
    refresh: str | None


@dataclass(frozen=True)
class SignInStep:
    """What the browser does next. cookies is set only when sign-in is complete."""

    status: str
    role: str | None = None
    tenant_id: uuid.UUID | None = None
    organisations: list[dict[str, Any]] | None = None
    challenge: str | None = None
    cookies: SessionCookies | None = None
    recovery_codes: list[str] | None = None


@dataclass(frozen=True)
class Membership:
    user: User
    tenant: Tenant
    settings: TenantSettings


# ---------------------------------------------------------------- request identity


def _may_sign_in(tenant: Tenant, user: User) -> bool:
    if user.status != "active":
        return False
    if tenant.status in ("setup", "active"):
        return True
    return (
        tenant.status == "offboarded"
        and tenant.offboarding_choice == "export_then_delete"
        and user.role == "admin"
        and user.all_departments
    )


async def load_auth_context(claims: dict[str, Any], *, allow_offboarded: bool = False) -> AuthContext | None:
    """Role, status, grants and levels as they are now, so a change applies to the next request."""
    granted = (
        select(func.array_agg(UserDepartment.department_id))
        .where(UserDepartment.user_id == User.id)
        .scalar_subquery()
    )
    try:
        user_id, tenant_id, session_id = (uuid.UUID(claims[k]) for k in ("sub", "tid", "sid"))
    except (KeyError, TypeError, ValueError):
        return None
    async with identity_session() as db:
        row = (
            await db.execute(
                select(User, Account.email, Account.token_version, Tenant, TenantSetting, granted)
                .join(Account, Account.id == User.account_id)
                .join(Tenant, Tenant.id == User.tenant_id)
                .join(TenantSetting, TenantSetting.tenant_id == User.tenant_id)
                .join(AuthSession, AuthSession.user_id == User.id)
                .where(
                    User.id == user_id,
                    User.tenant_id == tenant_id,
                    AuthSession.id == session_id,
                    AuthSession.revoked_at.is_(None),
                    AuthSession.absolute_expires_at > utcnow(),
                )
            )
        ).one_or_none()
    if row is None:
        return None
    user, email, token_version, tenant, settings, departments = row
    if token_version != claims.get("tv") or not _may_sign_in(tenant, user):
        return None
    if tenant.status == "offboarded" and not allow_offboarded:
        return None
    return build_auth_context(user, email, TenantSettings.model_validate(settings), departments or [])


def build_auth_context(
    user: User, email: str, settings: TenantSettings, departments: Iterable[uuid.UUID]
) -> AuthContext:
    tools = ROLE_TOOLBOX_ALLOWLIST[user.role] - {"report_security_incident"}
    if user.role in settings.incident_roles:
        tools = tools | {"report_security_incident"}
    return AuthContext(
        user_id=user.id,
        tenant_id=user.tenant_id,
        email=email,
        role=user.role,
        role_rank=ROLE_RANKS[user.role],
        allowed_tools=frozenset(tools),
        allowed_playbooks=ROLE_PLAYBOOK_ALLOWLIST[user.role],
        departments=frozenset(departments),
        all_departments=user.all_departments,
        max_access_level=settings.role_access_levels[user.role],
        language=user.language if user.language in settings.languages else settings.default_language,
        primary_department_id=user.primary_department_id,
    )


async def emails_of_users(db: AsyncSession, user_ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    """Needs the identity role. Pass only ids that the caller may already see."""
    ids = {i for i in user_ids if i}
    if not ids:
        return {}
    rows = await db.execute(
        select(User.id, Account.email).join(Account, Account.id == User.account_id).where(User.id.in_(ids))
    )
    return {user_id: email for user_id, email in rows}


async def profile(auth: AuthContext) -> dict[str, Any]:
    async with identity_session() as db:
        user = await db.get_one(User, auth.user_id)
        tenant = await db.get_one(Tenant, auth.tenant_id)
        settings = TenantSettings.model_validate(await db.get_one(TenantSetting, auth.tenant_id))
        has_mfa = await db.scalar(
            select(Account.mfa_secret.is_not(None)).where(Account.id == user.account_id)
        )
        query = select(Department).where(Department.tenant_id == auth.tenant_id).order_by(Department.name)
        if not auth.all_departments:
            query = query.where(Department.id.in_(auth.departments))
        departments = list(await db.scalars(query))
    return {
        "user_id": auth.user_id,
        "tenant_id": auth.tenant_id,
        "tenant_name": tenant.name,
        "tenant_status": tenant.status,
        "email": auth.email,
        "role": auth.role,
        "role_rank": auth.role_rank,
        "allowed_tools": sorted(auth.allowed_tools),
        "allowed_playbooks": sorted(auth.allowed_playbooks),
        "all_departments": auth.all_departments,
        "departments": departments,
        "max_access_level": auth.max_access_level,
        "language": auth.language,
        "languages": settings.languages,
        "ai_ready": settings.ready,
        "chat_history": settings.chat_history,
        "mfa_enabled": bool(has_mfa),
    }


async def set_language(auth: AuthContext, language: str) -> None:
    async with identity_session() as db:
        settings = TenantSettings.model_validate(await db.get_one(TenantSetting, auth.tenant_id))
        if language not in settings.languages:
            raise Invalid("Your organisation does not allow this language.")
        await db.execute(update(User).where(User.id == auth.user_id).values(language=language))
        await db.commit()


# ---------------------------------------------------------------- shared steps


async def _memberships(db: AsyncSession, account_id: uuid.UUID) -> list[Membership]:
    rows = await db.execute(
        select(User, Tenant, TenantSetting)
        .join(Tenant, Tenant.id == User.tenant_id)
        .join(TenantSetting, TenantSetting.tenant_id == User.tenant_id)
        .where(User.account_id == account_id)
        .order_by(Tenant.name)
    )
    found = [Membership(u, t, TenantSettings.model_validate(s)) for u, t, s in rows]
    return [m for m in found if _may_sign_in(m.tenant, m.user)]


async def _log_for_each(
    db: AsyncSession, memberships: list[Membership], event: str, severity: str, **details: Any
) -> None:
    # Always in the same order, so two sign-ins cannot wait for each other's audit chain.
    for m in sorted(memberships, key=lambda m: m.tenant.id):
        await record_security_event(
            db=db,
            tenant_id=m.tenant.id,
            user_id=m.user.id,
            event_type=event,
            severity=severity,
            details=details,
        )


async def _fail(
    db: AsyncSession, account: Account, memberships: list[Membership], event: str, message: str
) -> NotSignedIn:
    """Count a failure. The strictest limits of the person's organisations apply."""
    attempts = min((m.settings.lockout_attempts for m in memberships), default=5)
    minutes = max((m.settings.lockout_minutes for m in memberships), default=15)
    account.failed_login_count += 1
    locked = account.failed_login_count >= attempts
    if locked:
        account.failed_login_count = 0
        account.locked_until = utcnow() + timedelta(minutes=minutes)
        account.status = "locked"
    await _log_for_each(db, memberships, event, "HIGH" if locked else "MEDIUM", account_locked=locked)
    await db.commit()
    return NotSignedIn(message)


def _is_locked(account: Account) -> bool:
    return account.locked_until is not None and account.locked_until > utcnow()


async def _challenge(
    db: AsyncSession, purpose: str, method: str, account_id: uuid.UUID, user_id: uuid.UUID | None = None
) -> str:
    token = new_token()
    db.add(
        LoginChallenge(
            account_id=account_id,
            user_id=user_id,
            purpose=purpose,
            method=method,
            token_hash=hash_token(token),
            expires_at=utcnow() + CHALLENGE_LIFE,
        )
    )
    await db.flush()
    return token


async def _open_challenge(db: AsyncSession, token: str, *purposes: str) -> LoginChallenge:
    challenge = await db.scalar(
        select(LoginChallenge)
        .where(
            LoginChallenge.token_hash == hash_token(token),
            LoginChallenge.account_id.is_not(None),
            LoginChallenge.purpose.in_(purposes),
            LoginChallenge.used_at.is_(None),
            LoginChallenge.expires_at > utcnow(),
            LoginChallenge.attempts < CHALLENGE_ATTEMPTS,
        )
        .with_for_update()
    )
    if challenge is None:
        raise NotSignedIn("This sign-in has expired. Please start again.")
    return challenge


def _mfa_applies(membership: Membership) -> bool:
    policy = membership.settings.mfa_policy
    return policy == "everyone" or (policy == "admins" and membership.user.role == "admin")


async def continue_sign_in(
    db: AsyncSession, account: Account, method: str, tenant_id: uuid.UUID | None
) -> SignInStep:
    """Identity is proven. Choose the organisation, then apply its MFA rule. Commits."""
    memberships = await _memberships(db, account.id)
    if method == "google":
        memberships = [m for m in memberships if m.settings.google_login]
    if tenant_id is not None:
        memberships = [m for m in memberships if m.tenant.id == tenant_id]
    if not memberships:
        raise NotSignedIn(SIGN_IN_FAILED)
    if len(memberships) > 1:
        token = await _challenge(db, "choose_organisation", method, account.id)
        await db.commit()
        choices = [{"tenant_id": m.tenant.id, "name": m.tenant.name} for m in memberships]
        return SignInStep("choose_organisation", challenge=token, organisations=choices)
    chosen = memberships[0]
    if _mfa_applies(chosen):
        purpose = "mfa" if account.mfa_secret else "mfa_setup"
        token = await _challenge(db, purpose, method, account.id, chosen.user.id)
        await db.commit()
        return SignInStep("mfa_required" if purpose == "mfa" else "mfa_setup_required", challenge=token)
    return await _complete(db, account, chosen, method)


async def _complete(
    db: AsyncSession, account: Account, chosen: Membership, method: str, codes: list[str] | None = None
) -> SignInStep:
    account.failed_login_count = 0
    account.locked_until = None
    account.status = "active"
    now = utcnow()
    refresh = new_token()
    session = AuthSession(
        account_id=account.id,
        user_id=chosen.user.id,
        token_hash=hash_token(refresh),
        expires_at=now + SESSION_IDLE,
        absolute_expires_at=now + SESSION_ABSOLUTE,
    )
    db.add(session)
    await db.flush()
    await record_security_event(
        db=db,
        tenant_id=chosen.tenant.id,
        user_id=chosen.user.id,
        event_type="LOGIN",
        details={"method": method, "mfa": _mfa_applies(chosen)},
    )
    await db.commit()
    access = create_access_token(chosen.user, session.id, account.token_version)
    return SignInStep(
        "ok",
        role=chosen.user.role,
        tenant_id=chosen.tenant.id,
        cookies=SessionCookies(access, refresh),
        recovery_codes=codes,
    )


async def _chosen(db: AsyncSession, challenge: LoginChallenge) -> tuple[Account, Membership]:
    account = await db.get_one(Account, challenge.account_id, with_for_update=True)
    chosen = next((m for m in await _memberships(db, account.id) if m.user.id == challenge.user_id), None)
    if chosen is None or _is_locked(account):
        raise NotSignedIn(SIGN_IN_FAILED)
    return account, chosen


# ---------------------------------------------------------------- password sign-in


async def login(email: str, password: str, tenant_id: uuid.UUID | None, address: str) -> SignInStep:
    await enforce_login_rate(address, email)
    async with identity_session() as db:
        account = await db.scalar(select(Account).where(Account.email == email).with_for_update())
        # Always verify something, so the answer takes the same time for an unknown email.
        correct = await asyncio.to_thread(verify_password, password, account and account.hashed_password)
        if account is None or _is_locked(account):
            raise NotSignedIn(SIGN_IN_FAILED)
        if not correct:
            raise await _fail(db, account, await _memberships(db, account.id), "LOGIN_FAILED", SIGN_IN_FAILED)
        return await continue_sign_in(db, account, "password", tenant_id)


async def select_organisation(token: str, tenant_id: uuid.UUID) -> SignInStep:
    async with identity_session() as db:
        challenge = await _open_challenge(db, token, "choose_organisation")
        challenge.used_at = utcnow()
        account = await db.get_one(Account, challenge.account_id, with_for_update=True)
        if _is_locked(account):
            raise NotSignedIn(SIGN_IN_FAILED)
        return await continue_sign_in(db, account, challenge.method, tenant_id)


# ---------------------------------------------------------------- MFA


async def verify_mfa(token: str, code: str) -> SignInStep:
    async with identity_session() as db:
        challenge = await _open_challenge(db, token, "mfa")
        account, chosen = await _chosen(db, challenge)
        step = mfa.matching_step(decrypt_secret(account.mfa_secret), code, account.mfa_last_step)
        recovery = mfa.hash_recovery_code(code)
        if step is not None:
            account.mfa_last_step = step
        elif recovery in account.recovery_code_hashes:
            account.recovery_code_hashes = [h for h in account.recovery_code_hashes if h != recovery]
        else:
            challenge.attempts += 1
            raise await _fail(db, account, [chosen], "MFA_FAILED", CODE_FAILED)
        challenge.used_at = utcnow()
        return await _complete(db, account, chosen, challenge.method)


async def start_mfa_setup(token: str) -> tuple[str, str]:
    async with identity_session() as db:
        challenge = await _open_challenge(db, token, "mfa_setup")
        account, _ = await _chosen(db, challenge)
        return await _start_setup(db, challenge, account)


async def start_mfa_setup_signed_in(auth: AuthContext) -> tuple[str, str]:
    async with identity_session() as db:
        user = await db.get_one(User, auth.user_id)
        account = await db.get_one(Account, user.account_id)
        await db.execute(
            delete(LoginChallenge).where(
                LoginChallenge.user_id == auth.user_id, LoginChallenge.method == "session"
            )
        )
        token = await _challenge(db, "mfa_setup", "session", account.id, user.id)
        return await _start_setup(db, await _open_challenge(db, token, "mfa_setup"), account)


async def _start_setup(db: AsyncSession, challenge: LoginChallenge, account: Account) -> tuple[str, str]:
    if account.mfa_secret:
        raise Conflict("MFA is already set up.")
    secret = mfa.new_secret()
    challenge.pending_secret = encrypt_secret(secret)
    await db.commit()
    return secret, mfa.otpauth_uri(secret, account.email)


async def _finish_setup(
    db: AsyncSession, challenge: LoginChallenge, account: Account, member: Membership, code: str
) -> list[str]:
    if account.mfa_secret or not challenge.pending_secret:
        raise Conflict("Start the MFA setup again.")
    step = mfa.matching_step(decrypt_secret(challenge.pending_secret), code, None)
    if step is None:
        challenge.attempts += 1
        raise await _fail(db, account, [member], "MFA_FAILED", CODE_FAILED)
    codes, hashes = mfa.new_recovery_codes()
    account.mfa_secret, account.mfa_last_step = challenge.pending_secret, step
    account.recovery_code_hashes = hashes
    challenge.used_at, challenge.pending_secret = utcnow(), None
    await record_security_event(
        db=db, tenant_id=member.tenant.id, user_id=member.user.id, event_type="MFA_ENABLED", severity="MEDIUM"
    )
    return codes


async def finish_mfa_setup(token: str, code: str) -> SignInStep:
    async with identity_session() as db:
        challenge = await _open_challenge(db, token, "mfa_setup")
        account, chosen = await _chosen(db, challenge)
        codes = await _finish_setup(db, challenge, account, chosen, code)
        return await _complete(db, account, chosen, challenge.method, codes)


async def finish_mfa_setup_signed_in(auth: AuthContext, code: str) -> list[str]:
    async with identity_session() as db:
        challenge = await db.scalar(
            select(LoginChallenge)
            .where(
                LoginChallenge.user_id == auth.user_id,
                LoginChallenge.method == "session",
                LoginChallenge.used_at.is_(None),
                LoginChallenge.expires_at > utcnow(),
                LoginChallenge.attempts < CHALLENGE_ATTEMPTS,
            )
            .with_for_update()
        )
        if challenge is None:
            raise Conflict("Start the MFA setup again.")
        account, member = await _chosen(db, challenge)
        codes = await _finish_setup(db, challenge, account, member, code)
        await db.commit()
        return codes


# ---------------------------------------------------------------- sessions


async def refresh_session(token: str) -> SessionCookies:
    """Renew the session. Using an old refresh token again ends the session, because it may be stolen."""
    hashed = hash_token(token)
    async with identity_session() as db:
        session = await db.scalar(
            select(AuthSession)
            .where(
                (AuthSession.token_hash == hashed) | (AuthSession.previous_token_hash == hashed),
                AuthSession.user_id.is_not(None),
            )
            .with_for_update()
        )
        now = utcnow()
        if (
            session is None
            or session.revoked_at
            or session.expires_at <= now
            or session.absolute_expires_at <= now
        ):
            raise NotSignedIn("Please sign in.")
        user = await db.get_one(User, session.user_id)
        tenant = await db.get_one(Tenant, user.tenant_id)
        account = await db.get_one(Account, session.account_id)
        if not _may_sign_in(tenant, user):
            raise NotSignedIn("Please sign in.")
        refresh = None
        if session.token_hash == hashed:
            refresh = new_token()
            session.previous_token_hash, session.token_hash = hashed, hash_token(refresh)
            session.rotated_at = now
            session.expires_at = min(now + SESSION_IDLE, session.absolute_expires_at)
        elif session.rotated_at is None or session.rotated_at + REFRESH_GRACE < now:
            session.revoked_at = now
            await record_security_event(
                db=db,
                tenant_id=tenant.id,
                user_id=user.id,
                event_type="SESSION_REUSE_BLOCKED",
                severity="HIGH",
            )
            await db.commit()
            raise NotSignedIn("Please sign in.")
        await db.commit()
        return SessionCookies(create_access_token(user, session.id, account.token_version), refresh)


async def logout(refresh: str | None, session_id: str | None) -> None:
    async with identity_session() as db:
        statement = update(AuthSession).where(AuthSession.user_id.is_not(None)).values(revoked_at=utcnow())
        if refresh:
            await db.execute(statement.where(AuthSession.token_hash == hash_token(refresh)))
        if session_id:
            await db.execute(statement.where(AuthSession.id == uuid.UUID(session_id)))
        await db.commit()


# ---------------------------------------------------------------- invites and resets


def check_new_password(password: str) -> None:
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise Invalid(f"The password must have at least {MIN_PASSWORD_LENGTH} characters.")


async def accept_invite(token: str, password: str, address: str) -> None:
    """A new person sets a password. A person with an account proves it and keeps that password."""
    await enforce_limit(f"invite:{address}", 20)
    async with identity_session() as db:
        invite = await db.scalar(
            select(Invite)
            .where(
                Invite.token_hash == hash_token(token), Invite.used_at.is_(None), Invite.expires_at > utcnow()
            )
            .with_for_update()
        )
        if invite is None:
            raise Invalid(LINK_FAILED)
        user = await db.get_one(User, invite.user_id)
        tenant = await db.get_one(Tenant, invite.tenant_id)
        account = await db.get_one(Account, user.account_id, with_for_update=True)
        if user.status != "invited" or tenant.status not in ("setup", "active") or _is_locked(account):
            raise Invalid(LINK_FAILED)
        if account.hashed_password:
            if not await asyncio.to_thread(verify_password, password, account.hashed_password):
                await _fail(db, account, await _memberships(db, account.id), "LOGIN_FAILED", LINK_FAILED)
                raise Invalid(LINK_FAILED)
        else:
            check_new_password(password)
            account.hashed_password = await asyncio.to_thread(hash_password, password)
        await activate_membership(db, user)
        await db.commit()


async def activate_membership(db: AsyncSession, user: User) -> None:
    user.status = "active"
    await db.execute(
        update(Invite).where(Invite.user_id == user.id, Invite.used_at.is_(None)).values(used_at=utcnow())
    )
    await record_security_event(
        db=db, tenant_id=user.tenant_id, user_id=user.id, event_type="INVITE_ACCEPTED", department_ids=[]
    )


async def request_reset(email: str, address: str) -> None:
    """Says nothing about whether the email exists."""
    await enforce_limit(f"forgot-address:{address}", 20, 3600)
    await enforce_limit(f"forgot:{email}", RESETS_PER_HOUR, 3600)
    async with identity_session() as db:
        account = await db.scalar(select(Account).where(Account.email == email))
        if account and await _memberships(db, account.id):
            await queue_reset(db, account.id)
            await db.commit()


async def queue_reset(db: AsyncSession, account_id: uuid.UUID) -> None:
    """The worker creates the link when it sends the email, so no token is ever stored in the queue."""
    reset = ResetToken(account_id=account_id, expires_at=utcnow() + RESET_LIFE)
    db.add(reset)
    await db.flush()
    await enqueue_job(db, None, "email", {"kind": "reset", "reset_id": str(reset.id)})


async def reset_password(token: str, password: str, address: str) -> None:
    """Applies to every organisation of the person and ends all their sessions."""
    await enforce_limit(f"reset:{address}", 20)
    check_new_password(password)
    async with identity_session() as db:
        reset = await db.scalar(
            select(ResetToken)
            .where(
                ResetToken.token_hash == hash_token(token),
                ResetToken.used_at.is_(None),
                ResetToken.expires_at > utcnow(),
            )
            .with_for_update()
        )
        if reset is None:
            raise Invalid("This link is not valid or has expired. Ask for a new one.")
        now: datetime = utcnow()
        account = await db.get_one(Account, reset.account_id, with_for_update=True)
        account.hashed_password = await asyncio.to_thread(hash_password, password)
        account.token_version += 1
        account.failed_login_count, account.locked_until, account.status = 0, None, "active"
        await db.execute(
            update(ResetToken)
            .where(ResetToken.account_id == account.id, ResetToken.used_at.is_(None))
            .values(used_at=now)
        )
        await db.execute(
            update(LoginChallenge).where(LoginChallenge.account_id == account.id).values(used_at=now)
        )
        await db.execute(delete(AuthSession).where(AuthSession.account_id == account.id))
        await _log_for_each(db, await _memberships(db, account.id), "PASSWORD_RESET", "MEDIUM")
        await db.commit()
