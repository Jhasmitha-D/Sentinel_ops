"""Google sign-in with OpenID Connect, PKCE, state and nonce.

It only proves the email. The person must already be invited by an organisation that allows Google
sign-in, and that organisation's MFA rule still applies.
"""

import asyncio
import base64
import hashlib
import hmac
import uuid
from datetime import timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import select

from app.core.config import get_settings
from app.core.rate_limiter import enforce_limit
from app.core.security import new_token
from app.db.models import Account, Invite, Tenant, TenantSetting, User, utcnow
from app.db.session import identity_session
from app.services.errors import Invalid, NotSignedIn
from app.services.identity import (
    SIGN_IN_FAILED,
    SignInStep,
    _is_locked,
    activate_membership,
    continue_sign_in,
)

AUTHORISE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105
KEYS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ["https://accounts.google.com", "accounts.google.com"]
STATE_LIFE = timedelta(minutes=10)


def redirect_uri() -> str:
    return f"{get_settings().frontend_url}/google-callback"


def start(tenant_id: uuid.UUID | None) -> tuple[str, str]:
    """The address to send the browser to, and the value of the short-lived state cookie."""
    settings = get_settings()
    if not settings.google_client_id:
        raise Invalid("Google sign-in is not available.")
    state, nonce, verifier = new_token(), new_token(), new_token()
    cookie = jwt.encode(
        {
            "state": state,
            "nonce": nonce,
            "verifier": verifier,
            "tenant_id": str(tenant_id) if tenant_id else None,
            "aud": "sentinel-google",
            "exp": utcnow() + STATE_LIFE,
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    query = urlencode(
        {
            "client_id": settings.google_client_id,
            "redirect_uri": redirect_uri(),
            "response_type": "code",
            "scope": "openid email",
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
    )
    return f"{AUTHORISE_URL}?{query}", cookie


async def exchange_code(code: str, verifier: str) -> dict[str, Any]:
    """Swap the code for an ID token and check its signature, issuer, audience and expiry."""
    settings = get_settings()
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(
            TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": redirect_uri(),
                "grant_type": "authorization_code",
                "code_verifier": verifier,
            },
        )
        if response.status_code != 200:
            raise NotSignedIn(SIGN_IN_FAILED)
        token = response.json().get("id_token", "")
        keys = jwt.PyJWKSet.from_dict((await client.get(KEYS_URL)).json())
    key = keys[jwt.get_unverified_header(token)["kid"]]
    return await asyncio.to_thread(
        jwt.decode,
        token,
        key.key,
        algorithms=["RS256"],
        audience=settings.google_client_id,
        issuer=ISSUERS,
        options={"require": ["exp", "iss", "aud", "email", "nonce"]},
        leeway=30,
    )


async def finish(code: str, state: str, cookie: str | None, address: str) -> SignInStep:
    await enforce_limit(f"google:{address}", 30)
    try:
        saved = jwt.decode(
            cookie or "", get_settings().jwt_secret, algorithms=["HS256"], audience="sentinel-google"
        )
        if not hmac.compare_digest(saved["state"].encode(), state.encode()):
            raise NotSignedIn(SIGN_IN_FAILED)
        claims = await exchange_code(code, saved["verifier"])
    except (jwt.PyJWTError, httpx.HTTPError, KeyError, ValueError):
        raise NotSignedIn(SIGN_IN_FAILED) from None
    if claims.get("email_verified") is not True or claims.get("nonce") != saved["nonce"]:
        raise NotSignedIn(SIGN_IN_FAILED)
    tenant_id = uuid.UUID(saved["tenant_id"]) if saved.get("tenant_id") else None
    return await sign_in_verified(claims["email"].strip().lower(), tenant_id)


async def sign_in_verified(email: str, tenant_id: uuid.UUID | None) -> SignInStep:
    """Never creates an account. Accepts a live invite when it is the only way in, or was chosen."""
    async with identity_session() as db:
        account = await db.scalar(select(Account).where(Account.email == email).with_for_update())
        if account is None or _is_locked(account):
            raise NotSignedIn(SIGN_IN_FAILED)
        rows = await db.execute(
            select(User)
            .join(Tenant, Tenant.id == User.tenant_id)
            .join(TenantSetting, TenantSetting.tenant_id == User.tenant_id)
            .where(
                User.account_id == account.id,
                TenantSetting.google_login,
                Tenant.status.in_(("setup", "active")),
                User.status.in_(("active", "invited")),
            )
        )
        people = list(rows.scalars())
        active = [u for u in people if u.status == "active"]
        for user in people:
            if user.status != "invited" or not (
                user.tenant_id == tenant_id or (not tenant_id and not active)
            ):
                continue
            live = await db.scalar(
                select(Invite.id).where(
                    Invite.user_id == user.id, Invite.used_at.is_(None), Invite.expires_at > utcnow()
                )
            )
            if live:
                await activate_membership(db, user)
        await db.flush()
        return await continue_sign_in(db, account, "google", tenant_id)
