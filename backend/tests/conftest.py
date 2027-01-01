"""Shared fixtures.

Tests need PostgreSQL 16 with pgvector. TEST_DATABASE_ADMIN_URL is an account that may create
databases and roles; the tests create and migrate the database "sentinel_test" with it, then run the
application with its own limited account.
"""

import os
import uuid
from dataclasses import dataclass, field

ADMIN_URL = os.environ.get(
    "TEST_DATABASE_ADMIN_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/postgres"
).replace("postgresql://", "postgresql+asyncpg://", 1)
TEST_DATABASE = "sentinel_test"
_HOST = ADMIN_URL.rsplit("@", 1)[1].rsplit("/", 1)[0]

os.environ.update(
    APP_ENV="test",
    DATABASE_URL=f"postgresql+asyncpg://sentinel_app_test:app-test-password@{_HOST}/{TEST_DATABASE}",
    MIGRATION_DATABASE_URL=ADMIN_URL.rsplit("/", 1)[0] + f"/{TEST_DATABASE}",
    JWT_SECRET="test-jwt-secret-that-is-long-enough-000",
    AUDIT_HMAC_KEY="test-audit-key-that-is-long-enough-0000",
    ENCRYPTION_KEY="dGVzdC1lbmNyeXB0aW9uLWtleS0zMi1ieXRlcyEhISE=",
    ALLOWED_ORIGINS="https://app.test",
    PLATFORM_ADMIN_EMAIL="platform@example.com",
    FILE_STORAGE="local",
    OPENAI_API_KEY="",
    GEMINI_API_KEY="",
)

import importlib.util
import sys
import types

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.security import (
    ACCESS_COOKIE,
    CSRF_COOKIE,
    CSRF_HEADER,
    PLATFORM_COOKIE,
    ROLE_PLAYBOOK_ALLOWLIST,
    ROLE_RANKS,
    ROLE_TOOLBOX_ALLOWLIST,
    AuthContext,
    create_access_token,
    hash_password,
    hash_token,
    new_token,
)
from app.db.models import (
    Account,
    AuthSession,
    Base,
    Category,
    Department,
    PlatformAdmin,
    PlatformSetting,
    Tenant,
    TenantSetting,
    User,
    UserDepartment,
    utcnow,
)
from app.db.session import get_engine, identity_session, system_session, tenant_session
from app.services.identity import SESSION_ABSOLUTE, SESSION_IDLE, load_auth_context


def _stand_ins() -> None:
    """Simple stand-ins for Thread 2's modules, used only while those are not merged."""
    import re

    def module(name: str, **members) -> None:
        if importlib.util.find_spec(name) is None:
            sys.modules[name] = types.ModuleType(name)
            sys.modules[name].__dict__.update(members)

    @dataclass(frozen=True)
    class OutputPolicy:
        redaction_types: frozenset
        approved_contacts: frozenset

    def sanitize_model_output(text, tenant_id, policy=None):
        keep = policy.approved_contacts if policy else frozenset()
        clean = re.sub(
            r"[\w.+-]+@[\w-]+\.[\w.]+", lambda m: m[0] if m[0] in keep else "[REDACTED-EMAIL]", text
        )
        return clean, clean != text

    files: dict[str, bytes] = {}

    class FileNotStored(Exception):
        pass

    async def save(key, data):
        files[key] = data

    async def read(key):
        if key not in files:
            raise FileNotStored(key)
        return files[key]

    async def remove(key):
        files.pop(key, None)

    async def get_spend_summary(db, tenant_id=None):
        if tenant_id is None:
            return {"cap_usd": 25, "used_usd": 0, "organisations": []}
        return {
            "month_used_usd": 0,
            "month_limit_usd": 5,
            "state": "ok",
            "reason": None,
            "platform_cap_reached": False,
            "daily": [],
            "reindex": None,
        }

    if importlib.util.find_spec("app.guardrails") is None:
        sys.modules["app.guardrails"] = types.ModuleType("app.guardrails")
        sys.modules["app.guardrails"].__path__ = []
    module(
        "app.guardrails.output_guard", OutputPolicy=OutputPolicy, sanitize_model_output=sanitize_model_output
    )
    module("app.services.storage", FileNotStored=FileNotStored, save=save, read=read, delete=remove)
    module("app.services.spend", get_spend_summary=get_spend_summary)
    import app.services as services

    for name in ("storage", "spend"):
        if f"app.services.{name}" in sys.modules:
            setattr(services, name, sys.modules[f"app.services.{name}"])


_stand_ins()

PASSWORD = "correct horse battery"
PASSWORD_HASH = hash_password(PASSWORD)


# ---------------------------------------------------------------- AuthContext without a database


def make_auth(role: str, **changes) -> AuthContext:
    values = {
        "user_id": uuid.uuid4(),
        "tenant_id": uuid.uuid4(),
        "email": f"{role}@example.com",
        "role": role,
        "role_rank": ROLE_RANKS[role],
        "allowed_tools": ROLE_TOOLBOX_ALLOWLIST[role],
        "allowed_playbooks": ROLE_PLAYBOOK_ALLOWLIST[role],
        "max_access_level": ROLE_RANKS[role],
    }
    return AuthContext(**(values | changes))


@pytest.fixture
def viewer_auth() -> AuthContext:
    return make_auth("viewer")


@pytest.fixture
def analyst_auth() -> AuthContext:
    return make_auth("analyst")


@pytest.fixture
def admin_auth() -> AuthContext:
    """A department Admin."""
    return make_auth("admin", departments=frozenset({uuid.uuid4()}))


@pytest.fixture
def org_admin_auth() -> AuthContext:
    return make_auth("admin", all_departments=True)


# ---------------------------------------------------------------- database


@pytest.fixture(scope="session")
def _migrated() -> None:
    import asyncio
    import threading

    async def recreate() -> None:
        engine = create_async_engine(ADMIN_URL, isolation_level="AUTOCOMMIT", poolclass=NullPool)
        async with engine.connect() as connection:
            await connection.execute(text(f"DROP DATABASE IF EXISTS {TEST_DATABASE} WITH (FORCE)"))
            await connection.execute(text(f"CREATE DATABASE {TEST_DATABASE}"))
        await engine.dispose()

    def prepare() -> None:
        asyncio.run(recreate())
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        config = Config(os.path.join(here, "alembic.ini"))
        config.set_main_option("script_location", os.path.join(here, "migrations"))
        command.upgrade(config, "head")

    # In a thread, because pytest-asyncio already runs an event loop in this one.
    errors: list[BaseException] = []

    def run() -> None:
        try:
            prepare()
        except BaseException as error:
            errors.append(error)

    thread = threading.Thread(target=run)
    thread.start()
    thread.join()
    if errors:
        raise errors[0]


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def owner_engine(_migrated):
    """Bypasses row security. Only for cleaning up and for tampering in tests."""
    engine = create_async_engine(os.environ["MIGRATION_DATABASE_URL"], poolclass=NullPool)
    yield engine
    await engine.dispose()
    await get_engine().dispose()


@pytest_asyncio.fixture(loop_scope="session")
async def database(owner_engine):
    """An empty, migrated database."""
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables if t.name != PlatformSetting.__tablename__)
    async with owner_engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        await connection.execute(text("UPDATE platform_settings SET monthly_cap_usd = 25"))
    return owner_engine


@dataclass
class Member:
    """A person in an organisation. auth is their identity as the application loads it."""

    user: User
    email: str
    cookies: dict[str, str]
    claims: dict
    auth: AuthContext


@dataclass
class Org:
    tenant: Tenant
    departments: dict[str, Department] = field(default_factory=dict)
    categories: dict[str, Category] = field(default_factory=dict)

    @property
    def id(self) -> uuid.UUID:
        return self.tenant.id

    async def set(self, **settings) -> None:
        async with system_session(self.id) as db:
            row = await db.get(TenantSetting, self.id)
            for name, value in settings.items():
                setattr(row, name, value)
            await db.commit()

    async def member(
        self,
        role: str = "viewer",
        departments: tuple[str, ...] = (),
        all_departments: bool = False,
        email: str | None = None,
        primary: str | None = None,
    ) -> Member:
        email = email or f"{role}-{uuid.uuid4().hex[:8]}@example.com"
        primary = primary or (departments[0] if departments else None)
        async with identity_session() as db:
            account = await db.scalar(select(Account).where(Account.email == email))
            if account is None:
                account = Account(email=email, hashed_password=PASSWORD_HASH)
                db.add(account)
                await db.flush()
            user = User(
                tenant_id=self.id,
                account_id=account.id,
                role=role,
                all_departments=all_departments,
                primary_department_id=self.departments[primary].id if primary else None,
                status="active",
            )
            db.add(user)
            await db.flush()
            for name in departments:
                db.add(
                    UserDepartment(
                        tenant_id=self.id, user_id=user.id, department_id=self.departments[name].id
                    )
                )
            now = utcnow()
            session = AuthSession(
                account_id=account.id,
                user_id=user.id,
                token_hash=hash_token(new_token()),
                expires_at=now + SESSION_IDLE,
                absolute_expires_at=now + SESSION_ABSOLUTE,
            )
            db.add(session)
            await db.commit()
        token = create_access_token(user, session.id, account.token_version)
        claims = {
            "sub": str(user.id),
            "tid": str(self.id),
            "sid": str(session.id),
            "tv": account.token_version,
        }
        auth = await load_auth_context(claims)
        assert auth is not None
        return Member(user, email, {ACCESS_COOKIE: token}, claims, auth)


@pytest_asyncio.fixture(loop_scope="session")
async def make_org(database):
    """make_org(name) creates an active organisation with HR, IT and Finance and their categories."""

    async def create(name: str = "Acme", ready: bool = True) -> Org:
        tenant = Tenant(name=name, status="active" if ready else "setup")
        async with identity_session() as db:
            db.add(tenant)
            await db.flush()
            setup = (
                {"ai_mode": "paid", "timezone": "Asia/Kolkata", "security_emails": ["security@example.com"]}
                if ready
                else {}
            )
            db.add(TenantSetting(tenant_id=tenant.id, **setup))
            await db.commit()
        org = Org(tenant)
        async with system_session(tenant.id) as db:
            for department in ("HR", "IT", "Finance"):
                org.departments[department] = Department(tenant_id=tenant.id, name=department)
            for category, playbook in (("HR", "hr_policy"), ("IT", "it_policy")):
                org.categories[category] = Category(tenant_id=tenant.id, name=category, playbook=playbook)
            db.add_all([*org.departments.values(), *org.categories.values()])
            await db.commit()
        return org

    return create


@pytest_asyncio.fixture(loop_scope="session")
async def org(make_org) -> Org:
    return await make_org()


@pytest_asyncio.fixture(loop_scope="session")
async def outbox(database, monkeypatch) -> list[dict]:
    """Emails are collected here and never sent."""
    sent: list[dict] = []

    async def collect(recipients, subject, body):
        sent.append({"to": recipients, "subject": subject, "body": body})

    monkeypatch.setattr("app.services.email.send", collect)
    return sent


@pytest_asyncio.fixture(loop_scope="session")
async def platform_client(database):
    """A signed-in platform admin."""
    now = utcnow()
    token = new_token()
    async with identity_session() as db:
        admin = PlatformAdmin(email="platform@example.com", hashed_password=PASSWORD_HASH)
        db.add(admin)
        await db.flush()
        db.add(
            AuthSession(
                platform_admin_id=admin.id,
                token_hash=hash_token(token),
                expires_at=now + SESSION_IDLE,
                absolute_expires_at=now + SESSION_ABSOLUTE,
            )
        )
        await db.commit()
    async with make_client({PLATFORM_COOKIE: token}) as client:
        yield client


@pytest.fixture
def session_for():
    """async with session_for(member) as db: the database as this person sees it."""
    return lambda member: tenant_session(member.auth)


# ---------------------------------------------------------------- HTTP


def make_client(cookies: dict[str, str] | None = None) -> AsyncClient:
    """Sends the cross-site header, as the web app does."""
    from app.main import app

    return AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="https://api.test",
        cookies={CSRF_COOKIE: "test-csrf", **(cookies or {})},
        headers={CSRF_HEADER: "test-csrf", "Origin": "https://app.test"},
    )


@pytest_asyncio.fixture(loop_scope="session")
async def client_for(database):
    """client_for(member) is signed in; client_for() is not."""
    clients: list[AsyncClient] = []

    def create(member: Member | None = None) -> AsyncClient:
        clients.append(make_client(member.cookies if member else None))
        return clients[-1]

    yield create
    for client in clients:
        await client.aclose()


# Offline AI providers and local files (Thread 2)
from tests.ai_fixtures import ai, gateway  # noqa: F401
