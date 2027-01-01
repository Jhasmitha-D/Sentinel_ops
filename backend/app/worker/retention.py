"""Daily deletion of expired logs, chats and short-lived sign-in records."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import retention


async def handle(db: AsyncSession, payload: dict[str, Any]) -> None:
    if tenant_id := payload.get("tenant_id"):
        await retention.apply_to_organisation(db, uuid.UUID(tenant_id))
    else:
        await retention.clean_platform(db)
