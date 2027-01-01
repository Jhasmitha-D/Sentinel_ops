"""Database sessions.

The application signs in as a login role that owns nothing and cannot bypass row-level security.
Every transaction then switches to one of two roles:

* sentinel_tenant: organisation data, filtered by row-level security from the settings below.
* sentinel_identity: accounts, sign-in, platform administration and the job queue. It has no
  access to documents, chats or incidents.

The role and the settings are transaction-local and are applied again after every commit, so a
pooled connection never carries them to another request.
"""

import json
import uuid
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager, suppress
from functools import lru_cache
from typing import Any

from fastapi import Depends
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import AuthContext, get_current_auth

TENANT_ROLE = "sentinel_tenant"
IDENTITY_ROLE = "sentinel_identity"
_ROLE_KEY = "sentinel_role"
_SCOPE_KEY = "sentinel_scope"


@lru_cache
def get_engine() -> AsyncEngine:
    return create_async_engine(
        get_settings().database_url, pool_size=10, max_overflow=10, pool_pre_ping=True, pool_recycle=1800
    )


@lru_cache
def _sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), class_=AsyncSession, expire_on_commit=False)


@event.listens_for(Session, "after_begin")
def _apply_scope(session: Session, _transaction: Any, connection: Any) -> None:
    role = session.info.get(_ROLE_KEY)
    if role is None:
        return
    connection.execute(text(f"SET LOCAL ROLE {role}"))
    connection.execute(
        text("SELECT set_config('app.scope', :scope, true)"), {"scope": session.info[_SCOPE_KEY]}
    )


@asynccontextmanager
async def _session(role: str, scope: dict[str, Any]) -> AsyncIterator[AsyncSession]:
    async with _sessionmaker()() as db:
        db.info[_ROLE_KEY] = role
        db.info[_SCOPE_KEY] = json.dumps(scope)
        yield db


def tenant_session(auth: AuthContext):
    """Organisation data as this person may see it. The caller commits."""
    return _session(
        TENANT_ROLE,
        {
            "actor": "user",
            "tenant_id": str(auth.tenant_id),
            "user_id": str(auth.user_id),
            "departments": [str(d) for d in auth.departments],
            "all_departments": auth.all_departments,
            "max_level": auth.max_access_level,
            "role_rank": auth.role_rank,
        },
    )


def system_session(tenant_id: uuid.UUID | str):
    """All data of one organisation, for worker jobs. The caller commits."""
    return _session(TENANT_ROLE, {"actor": "system", "tenant_id": str(uuid.UUID(str(tenant_id)))})


def platform_access_session(tenant_id: uuid.UUID, platform_admin_id: uuid.UUID):
    """Read one organisation's documents and chats while an approved access request is in force."""
    return _session(
        TENANT_ROLE,
        {"actor": "platform", "tenant_id": str(tenant_id), "user_id": str(platform_admin_id)},
    )


def identity_session():
    """Accounts, sign-in, platform administration and the queue. Only for the services that need it."""
    return _session(IDENTITY_ROLE, {"actor": "identity"})


@asynccontextmanager
async def as_identity(db: AsyncSession) -> AsyncIterator[AsyncSession]:
    """Switch an organisation session to the identity role inside the same transaction."""
    await db.flush()
    previous = db.info[_ROLE_KEY]
    db.info[_ROLE_KEY] = IDENTITY_ROLE
    await db.execute(text(f"SET LOCAL ROLE {IDENTITY_ROLE}"))
    try:
        yield db
        await db.flush()
    finally:
        db.info[_ROLE_KEY] = previous
        if db.is_active:
            # After a database error the transaction accepts nothing more, so the switch cannot matter.
            with suppress(DBAPIError):
                await db.execute(text(f"SET LOCAL ROLE {previous}"))


async def get_db(auth: AuthContext = Depends(get_current_auth)) -> AsyncGenerator[AsyncSession, None]:
    """The signed-in person's database session. The route or its service commits."""
    async with tenant_session(auth) as db:
        yield db
