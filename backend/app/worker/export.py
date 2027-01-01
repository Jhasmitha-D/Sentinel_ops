"""Builds the export of an organisation that is leaving."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import offboarding


async def handle(db: AsyncSession, payload: dict[str, Any]) -> None:
    await offboarding.build_export(db, uuid.UUID(payload["tenant_id"]), payload["decided_at"])
