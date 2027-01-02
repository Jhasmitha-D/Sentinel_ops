"""Demo data for local development: python scripts/seed.py

Creates the platform admin, three organisations with three departments and every role, one person
who belongs to the first two, and six months of sample cloud costs. Running it again changes nothing.
Every demo person has the password in DEMO_PASSWORD, or the default below.
"""

import asyncio
import os
import random
import sys
import uuid
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import func, select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.models import (  # noqa: E402
    Account,
    ApprovedContact,
    Category,
    CloudCost,
    Department,
    Tenant,
    TenantSetting,
    User,
    UserDepartment,
)
from app.db.session import get_engine, identity_session, system_session  # noqa: E402
from scripts.create_platform_admin import create_platform_admin  # noqa: E402

DEFAULT_PASSWORD = "demo-password-2027"
ORGANISATIONS = {
    "Acme Demo": "acme.example",
    "Globex Demo": "globex.example",
    "Initech Demo": "initech.example",
}
DEPARTMENTS = ("HR", "IT", "Finance")
CATEGORIES = {"HR": "hr_policy", "IT": "it_policy", "Finance": "finops_ops", "General": "general_policy"}
SERVICES = {
    "Virtual Machines": ("rg-web", "IT", 42),
    "Azure SQL Database": ("rg-data", "IT", 28),
    "Blob Storage": ("rg-data", "Finance", 7),
    "Azure OpenAI": ("rg-ai", "HR", 11),
    "Azure Monitor": ("rg-web", "Finance", 4),
}
# name: (role, all departments, granted departments)
PEOPLE = {
    "admin": ("admin", True, ()),
    "hr-admin": ("admin", False, ("HR",)),
    "analyst": ("analyst", False, ("IT", "Finance")),
    "viewer": ("viewer", False, ("HR",)),
}
SHARED_PERSON = "both@shared.example"


async def _account(email: str, hashed: str) -> uuid.UUID:
    async with identity_session() as db:
        account = await db.scalar(select(Account).where(Account.email == email))
        if account is None:
            account = Account(email=email, hashed_password=hashed)
            db.add(account)
            await db.commit()
        return account.id


async def _person(
    tenant_id: uuid.UUID,
    email: str,
    hashed: str,
    departments: dict[str, uuid.UUID],
    role: str,
    everywhere: bool,
    granted: tuple[str, ...],
) -> None:
    account_id = await _account(email, hashed)
    async with identity_session() as db:
        primary = departments[granted[0]] if granted else departments["IT"]
        user = User(
            tenant_id=tenant_id,
            account_id=account_id,
            role=role,
            all_departments=everywhere,
            primary_department_id=primary,
            status="active",
        )
        db.add(user)
        await db.flush()
        db.add_all(
            UserDepartment(tenant_id=tenant_id, user_id=user.id, department_id=departments[name])
            for name in granted
        )
        await db.commit()


def _costs(tenant_id: uuid.UUID, departments: dict[str, uuid.UUID], seed: int) -> list[CloudCost]:
    numbers = random.Random(seed)
    today = date.today()
    costs = []
    for day in (today - timedelta(days=n) for n in range(182)):
        for service, (group, department, usual) in SERVICES.items():
            amount = Decimal(str(round(usual * numbers.uniform(0.8, 1.25), 2)))
            costs.append(
                CloudCost(
                    tenant_id=tenant_id,
                    department_id=departments[department],
                    service=service,
                    resource_group=group,
                    date=day,
                    amount=amount,
                    source="sample",
                )
            )
    return costs


async def _organisation(name: str, domain: str, hashed: str, seed: int) -> bool:
    async with identity_session() as db:
        if await db.scalar(select(func.count()).select_from(Tenant).where(Tenant.name == name)):
            return False
        tenant = Tenant(name=name, status="setup", contract_terms="Demo organisation. Sample data only.")
        db.add(tenant)
        await db.flush()
        db.add(
            TenantSetting(
                tenant_id=tenant.id,
                timezone="Asia/Kolkata",
                security_emails=[f"security@{domain}"],
                languages=["en", "hi", "ta"],
                # The design default asks Admins for MFA; the demo turns it off so that it is easy to try.
                mfa_policy="off",
            )
        )
        await db.commit()
    async with system_session(tenant.id) as db:
        rows = [Department(id=uuid.uuid4(), tenant_id=tenant.id, name=d) for d in DEPARTMENTS]
        departments = {row.name: row.id for row in rows}
        db.add_all(rows)
        await db.flush()
        db.add_all(Category(tenant_id=tenant.id, name=c, playbook=p) for c, p in CATEGORIES.items())
        db.add(
            ApprovedContact(
                tenant_id=tenant.id, type="email", value=f"hr-help@{domain}", label="HR help desk"
            )
        )
        db.add_all(_costs(tenant.id, departments, seed))
        await db.commit()
    for person, (role, everywhere, granted) in PEOPLE.items():
        await _person(tenant.id, f"{person}@{domain}", hashed, departments, role, everywhere, granted)
    if seed <= 2:
        role, granted = ("analyst", ("HR",)) if seed == 1 else ("viewer", ("Finance",))
        await _person(tenant.id, SHARED_PERSON, hashed, departments, role, False, granted)
    return True


async def seed() -> None:
    if get_settings().is_production:
        raise SystemExit("Demo data is not allowed in production.")
    password = os.environ.get("DEMO_PASSWORD", DEFAULT_PASSWORD)
    await create_platform_admin(os.environ.get("PLATFORM_ADMIN_PASSWORD") or password)
    hashed = hash_password(password)
    for number, (name, domain) in enumerate(ORGANISATIONS.items(), start=1):
        created = await _organisation(name, domain, hashed, number)
        print(f"{name}: {'created' if created else 'already there'}")


async def main() -> None:
    await seed()
    await get_engine().dispose()
    print(f"Sign in as admin@acme.example, analyst@acme.example, viewer@acme.example or {SHARED_PERSON}.")


if __name__ == "__main__":
    asyncio.run(main())
