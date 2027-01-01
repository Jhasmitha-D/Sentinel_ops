"""Identity, tokens, password checks and role rules (design sections 4, 6 and 26)."""

import hashlib
import hmac
import secrets
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, Request, status

from app.core.config import get_settings
from app.db.models import User, utcnow

ACCESS_COOKIE = "sentinel_access"
REFRESH_COOKIE = "sentinel_refresh"
PLATFORM_COOKIE = "sentinel_platform"
GOOGLE_STATE_COOKIE = "sentinel_google_state"
CSRF_COOKIE = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"

ACCESS_TOKEN_MINUTES = 30
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 200

ROLE_RANKS: dict[str, int] = {"viewer": 1, "analyst": 2, "admin": 3}

ROLE_TOOLBOX_ALLOWLIST: dict[str, frozenset[str]] = {
    "viewer": frozenset({"search_policy_docs"}),
    "analyst": frozenset({"search_policy_docs", "query_cloud_spend", "report_security_incident"}),
    "admin": frozenset({"search_policy_docs", "query_cloud_spend", "report_security_incident"}),
}

# general_policy covers categories the organisation adds, so every role may use it (section 11).
ROLE_PLAYBOOK_ALLOWLIST: dict[str, frozenset[str]] = {
    "viewer": frozenset({"hr_policy", "it_policy", "security_incident", "general_policy"}),
    "analyst": frozenset({"hr_policy", "it_policy", "security_incident", "general_policy", "finops_ops"}),
    "admin": frozenset({"hr_policy", "it_policy", "security_incident", "general_policy", "finops_ops"}),
}


@dataclass(frozen=True)
class AuthContext:
    """Who is asking. Built from the database on every request, never from the token alone."""

    user_id: uuid.UUID
    tenant_id: uuid.UUID
    email: str
    role: str
    role_rank: int
    allowed_tools: frozenset[str]
    allowed_playbooks: frozenset[str]
    departments: frozenset[uuid.UUID] = field(default_factory=frozenset)
    all_departments: bool = False
    max_access_level: int = 1
    language: str = "en"
    primary_department_id: uuid.UUID | None = None

    @property
    def is_org_admin(self) -> bool:
        """An organisation-wide Admin: the Admin role with the all-departments flag."""
        return self.role == "admin" and self.all_departments

    def can_access_department(self, department_id: uuid.UUID | None) -> bool:
        return self.all_departments or department_id in self.departments


# ---------------------------------------------------------------- passwords and secrets

_hasher = PasswordHasher()
# Checked when an account does not exist, so the answer takes the same time.
DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(plain: str) -> str:
    return _hasher.hash(plain)


def verify_password(plain: str, hashed: str | None) -> bool:
    try:
        return _hasher.verify(hashed or DUMMY_HASH, plain) and hashed is not None
    except (Argon2Error, InvalidHashError):
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def keyed_hash(value: str) -> str:
    """A hash that cannot be reversed by guessing short values such as emails or recovery codes."""
    return hmac.new(get_settings().jwt_secret.encode(), value.encode(), hashlib.sha256).hexdigest()


def encrypt_secret(plain: str) -> str:
    return Fernet(get_settings().encryption_key.encode()).encrypt(plain.encode()).decode()


def decrypt_secret(cipher: str) -> str:
    return Fernet(get_settings().encryption_key.encode()).decrypt(cipher.encode()).decode()


# ---------------------------------------------------------------- access token


def create_access_token(user: User, session_id: uuid.UUID | None = None, token_version: int = 0) -> str:
    """Issue the short-lived token. It goes in an HttpOnly cookie and never in a response body."""
    now = utcnow()
    claims = {
        "sub": str(user.id),
        "tid": str(user.tenant_id),
        "sid": str(session_id) if session_id else None,
        "tv": token_version,
        "iat": now,
        "exp": now + timedelta(minutes=ACCESS_TOKEN_MINUTES),
        "aud": "sentinel-app",
    }
    return jwt.encode(claims, get_settings().jwt_secret, algorithm="HS256")


def decode_access_token(token: str) -> dict:
    return jwt.decode(
        token,
        get_settings().jwt_secret,
        algorithms=["HS256"],
        audience="sentinel-app",
        options={"require": ["exp", "sub", "sid", "tid"]},
    )


# ---------------------------------------------------------------- request identity


def not_signed_in() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in.")


async def _auth_from_cookie(request: Request, allow_offboarded: bool) -> AuthContext:
    from app.services.identity import load_auth_context

    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise not_signed_in()
    try:
        claims = decode_access_token(token)
    except jwt.PyJWTError:
        raise not_signed_in() from None
    auth = await load_auth_context(claims, allow_offboarded=allow_offboarded)
    if auth is None:
        raise not_signed_in()
    return auth


async def get_current_auth(request: Request) -> AuthContext:
    return await _auth_from_cookie(request, allow_offboarded=False)


async def get_auth_during_offboarding(request: Request) -> AuthContext:
    """Also lets an organisation-wide Admin of a leaving organisation in, to collect the export."""
    return await _auth_from_cookie(request, allow_offboarded=True)


async def _deny(request: Request, auth: AuthContext, message: str) -> HTTPException:
    """Log the refusal in its own transaction, so it stays although the request fails."""
    from app.db.session import tenant_session
    from app.services.audit_proof import record_security_event

    route = request.scope.get("route")
    async with tenant_session(auth) as db:
        await record_security_event(
            db=db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            event_type="ACCESS_DENIED",
            severity="MEDIUM",
            details={"method": request.method, "path": getattr(route, "path", "unknown")},
        )
        await db.commit()
    return HTTPException(status.HTTP_403_FORBIDDEN, message)


def require_min_role(role: str) -> Callable[..., Awaitable[AuthContext]]:
    needed = ROLE_RANKS[role]

    async def check(request: Request, auth: AuthContext = Depends(get_current_auth)) -> AuthContext:
        if auth.role_rank < needed:
            raise await _deny(request, auth, "You do not have permission to do this.")
        return auth

    return check


async def require_org_admin(request: Request, auth: AuthContext = Depends(get_current_auth)) -> AuthContext:
    if not auth.is_org_admin:
        raise await _deny(request, auth, "Only an organisation-wide Admin can do this.")
    return auth
