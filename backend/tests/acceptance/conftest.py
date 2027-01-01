"""Tests against the whole running application: API, worker, database and mail server.

They run only when ACCEPTANCE_API_URL is set, against infra/local/docker-compose.yml with its demo data
and the fixed offline AI answers. ACCEPTANCE_DATABASE_URL is the local owner account; the tests use it to
clear the request counters, because every test signs in from the same address.
"""

import asyncio
import json
import os
import re
import uuid
from contextlib import asynccontextmanager

import asyncpg
import httpx
import pytest
import pytest_asyncio

API = os.environ.get("ACCEPTANCE_API_URL", "")
MAIL = os.environ.get("ACCEPTANCE_MAIL_URL", "http://localhost:8025")
DATABASE = os.environ.get(
    "ACCEPTANCE_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/sentinelops"
)
PASSWORD = "demo-password-2027"


def pytest_collection_modifyitems(items):
    if not API:
        for item in items:
            if "acceptance" in item.path.parts:
                item.add_marker(pytest.mark.skip(reason="ACCEPTANCE_API_URL is not set"))


class Browser(httpx.AsyncClient):
    """Keeps cookies and sends the cross-site header, as the web app does."""

    def __init__(self) -> None:
        # Shorter than Uvicorn's 5 seconds, so a request never meets a connection the server is closing.
        limits = httpx.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=2)
        super().__init__(base_url=API, timeout=60, limits=limits)

    async def send(self, request: httpx.Request, **options) -> httpx.Response:
        request.headers["X-CSRF-Token"] = self.cookies.get("csrf_token") or ""
        return await super().send(request, **options)

    async def sign_in(self, email: str, tenant_id: str | None = None, password: str = PASSWORD) -> dict:
        await self.get("/health")
        body = {"email": email, "password": password, **({"tenant_id": tenant_id} if tenant_id else {})}
        response = await self.post("/api/auth/login", json=body)
        assert response.status_code == 200, response.text
        return response.json()

    async def ask(self, message: str, language: str = "en", **more) -> list[dict]:
        response = await self.post("/api/chat/stream", json={"message": message, "language": language, **more})
        assert response.status_code == 200, response.text
        return [json.loads(part[6:]) for part in response.text.split("\n\n") if part.startswith("data: ")]


def event(events: list[dict], kind: str) -> dict:
    return next(e for e in events if e["type"] == kind)


async def until(check, seconds: float = 30):
    """Wait for background work, and return what check() gives once it is true."""
    for _ in range(int(seconds * 4)):
        if found := await check():
            return found
        await asyncio.sleep(0.25)
    raise AssertionError("The background work did not finish in time")


async def emails_to(address: str) -> list[dict]:
    async with httpx.AsyncClient(base_url=MAIL) as mail:
        found = await mail.get("/api/v1/search", params={"query": f'to:"{address}"'})
        return found.json()["messages"]


async def email_token(address: str, page: str) -> str:
    """The single-use token in the newest email to this address."""

    async def newest():
        messages = await emails_to(address)
        return messages and messages[0]["ID"]

    async with httpx.AsyncClient(base_url=MAIL) as mail:
        text = (await mail.get(f"/api/v1/message/{await until(newest)}")).json()["Text"]
    found = re.search(rf"/{page}\?token=([\w.~%-]+)", text)
    assert found, text
    return found[1]


@asynccontextmanager
async def owner():
    connection = await asyncpg.connect(DATABASE)
    try:
        yield connection
    finally:
        await connection.close()


@pytest_asyncio.fixture(autouse=True, loop_scope="session")
async def fresh_counters():
    async with owner() as db:
        await db.execute("DELETE FROM rate_events")


@pytest_asyncio.fixture(loop_scope="session")
async def browser():
    """browser(email) is signed in; browser() is not."""
    opened: list[Browser] = []

    async def create(email: str | None = None, tenant_id: str | None = None) -> Browser:
        opened.append(Browser())
        if email:
            assert (await opened[-1].sign_in(email, tenant_id))["status"] == "ok"
        return opened[-1]

    yield create
    for client in opened:
        await client.aclose()


@pytest_asyncio.fixture(loop_scope="session")
async def admin(browser) -> Browser:
    """Acme's organisation-wide Admin, with the AI setup complete."""
    client = await browser("admin@acme.example")
    response = await client.patch(
        "/api/organisation/settings",
        json={"ai_mode": "paid", "confirm_ai_mode": True, "chat_history": False, "citations": True},
    )
    assert response.status_code == 200 and response.json()["ai_ready"], response.text
    return client


@pytest.fixture
def word() -> str:
    """A word no other test uses, so a search finds only this test's document."""
    return "zebra" + uuid.uuid4().hex[:10]


async def upload(client: Browser, title: str, text: str, department: str | None = None, level: int = 1) -> str:
    """Upload a document, wait for the worker and return its id."""
    categories = (await client.get("/api/organisation/categories")).json()
    me = (await client.get("/api/auth/me")).json()
    data = {"title": title, "access_level": str(level), "category_id": categories[0]["id"]}
    if department:
        data["department_id"] = next(d["id"] for d in me["departments"] if d["name"] == department)
    response = await client.post(
        "/api/documents/upload", data=data, files={"file": ("policy.md", text.encode(), "text/markdown")}
    )
    assert response.status_code == 202, response.text

    async def ready():
        rows = (await client.get("/api/documents", params={"q": title})).json()
        assert all(r["status"] != "failed" for r in rows), rows
        return next((r["id"] for r in rows if r["status"] == "ready"), None)

    return await until(ready)
