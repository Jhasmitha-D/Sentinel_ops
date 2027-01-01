import re

import pyotp
from sqlalchemy import select

from app.db.models import SecurityAuditLog
from app.db.session import system_session


def token_from(mail: dict) -> str:
    return re.search(r"token=([\w-]+)", mail["body"]).group(1)


def totp(secret: str, steps: int = 0) -> str:
    """steps moves to a later code, because each code works only once."""
    import time

    return pyotp.TOTP(secret).at(int(time.time()) + 30 * steps)


async def events(org, event: str | None = None) -> list[SecurityAuditLog]:
    async with system_session(org.id) as db:
        query = select(SecurityAuditLog).order_by(SecurityAuditLog.seq)
        if event:
            query = query.where(SecurityAuditLog.event_type == event)
        return list(await db.scalars(query))


def assert_no_token(response) -> None:
    """Cookie values never appear in the body."""
    for value in response.cookies.values():
        assert value not in response.text
    assert "access_token" not in response.text
