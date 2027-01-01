"""Sends one email. Links are created here, so no usable token is ever stored in the queue."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import email


async def handle(db: AsyncSession, payload: dict[str, Any]) -> None:
    await email.deliver(db, payload)


async def on_failed(db: AsyncSession, payload: dict[str, Any]) -> None:
    await email.record_failure(db, payload)
