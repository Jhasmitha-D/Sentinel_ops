"""Scans the files stored before an Admin turned malware scanning on."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import ingestion


async def handle(db: AsyncSession, payload: dict[str, Any]) -> None:
    await ingestion.rescan_tenant(db, uuid.UUID(payload["tenant_id"]))
