"""Create the first platform admin: python scripts/create_platform_admin.py

Uses PLATFORM_ADMIN_EMAIL and PLATFORM_ADMIN_PASSWORD, or asks for the password. It never changes an
existing admin. MFA is set up at the first sign-in.
"""

import asyncio
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.models import PlatformAdmin  # noqa: E402
from app.db.session import get_engine, identity_session  # noqa: E402
from app.services.identity import check_new_password  # noqa: E402
from app.services.platform_auth import log_platform_event  # noqa: E402


async def create_platform_admin(password: str) -> bool:
    email = get_settings().platform_admin_email.strip().lower()
    check_new_password(password)
    async with identity_session() as db:
        if await db.scalar(select(PlatformAdmin.id).where(PlatformAdmin.email == email)):
            return False
        admin = PlatformAdmin(email=email, hashed_password=hash_password(password))
        db.add(admin)
        await db.flush()
        log_platform_event(db, "PLATFORM_ADMIN_CREATED", admin.id, email)
        await db.commit()
        return True


async def main() -> None:
    password = os.environ.get("PLATFORM_ADMIN_PASSWORD") or getpass.getpass("Platform admin password: ")
    created = await create_platform_admin(password)
    await get_engine().dispose()
    print("Platform admin created." if created else "This platform admin already exists.")


if __name__ == "__main__":
    asyncio.run(main())
