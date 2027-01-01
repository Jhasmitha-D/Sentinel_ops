"""Sliding-window limits stored in PostgreSQL, so they hold across all replicas."""

import uuid
from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import delete, func, insert, select, text

from app.core.security import keyed_hash
from app.db.models import RateEvent, TenantSetting, utcnow

UPLOADS_PER_MINUTE = 20
LOGINS_PER_ADDRESS = 30
LOGINS_PER_EMAIL = 10
INCIDENT_DRAFTS_PER_HOUR = 5


class RateLimitExceeded(HTTPException):
    def __init__(self, retry_after: int) -> None:
        super().__init__(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many requests. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )


async def enforce_limit(key: str, limit: int, window_seconds: int = 60) -> None:
    """Count this attempt against key, or raise RateLimitExceeded."""
    from app.db.session import identity_session

    hashed = keyed_hash(key)
    async with identity_session() as db:
        await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": hashed})
        now = utcnow()
        since = now - timedelta(seconds=window_seconds)
        count, oldest = (
            await db.execute(
                select(func.count(), func.min(RateEvent.created_at)).where(
                    RateEvent.key == hashed, RateEvent.created_at > since
                )
            )
        ).one()
        if count >= limit:
            wait = window_seconds if oldest is None else (oldest - since).total_seconds()
            raise RateLimitExceeded(max(1, int(wait) + 1))
        await db.execute(delete(RateEvent).where(RateEvent.key == hashed, RateEvent.created_at <= since))
        await db.execute(insert(RateEvent).values(key=hashed, created_at=now))
        await db.commit()


async def enforce_sliding_window_rpm(user_id: uuid.UUID, tenant_id: uuid.UUID) -> None:
    """The organisation's chat limit, counted per person. Call it before the stream starts."""
    from app.db.session import identity_session

    async with identity_session() as db:
        limit = await db.scalar(
            select(TenantSetting.chat_rate_per_minute).where(TenantSetting.tenant_id == tenant_id)
        )
    await enforce_limit(f"chat:{tenant_id}:{user_id}", limit or 10)


async def enforce_upload_rate(user_id: uuid.UUID) -> None:
    await enforce_limit(f"upload:{user_id}", UPLOADS_PER_MINUTE)


async def enforce_login_rate(address: str, email: str) -> None:
    await enforce_limit(f"login-address:{address}", LOGINS_PER_ADDRESS)
    await enforce_limit(f"login-email:{email}", LOGINS_PER_EMAIL)
