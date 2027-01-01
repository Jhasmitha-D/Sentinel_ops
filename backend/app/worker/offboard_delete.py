"""Deletes all data of an organisation that has left."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import offboarding


async def handle(db: AsyncSession, payload: dict[str, Any]) -> None:
    await offboarding.delete_organisation(db, uuid.UUID(payload["tenant_id"]), payload["decided_at"])
