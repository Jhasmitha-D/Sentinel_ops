"""Rebuilds an organisation's search index after its AI provider changed."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import ingestion


async def handle(db: AsyncSession, payload: dict[str, Any]) -> None:
    await ingestion.reindex_tenant(db, uuid.UUID(payload["tenant_id"]))


async def on_failed(db: AsyncSession, payload: dict[str, Any]) -> None:
    await ingestion.mark_reindex_failed(db, uuid.UUID(payload["tenant_id"]))
