"""Deletes an incident draft that nobody confirmed in time."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import incidents


async def handle(db: AsyncSession, payload: dict[str, Any]) -> None:
    await incidents.expire_draft(db, uuid.UUID(payload["incident_id"]))
