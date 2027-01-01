"""Shared helpers for the AI and document tests: offline providers, local files and a job runner."""

import json
import uuid
from dataclasses import dataclass, field

import pytest
from sqlalchemy import func, select, update

from app.core.config import get_settings
from app.core.model_gateway import ModelGateway
from app.core.providers import catalog
from app.core.providers.fake import FakeProvider
from app.db.models import DocumentChunk, Job, PolicyDocument, SecurityAuditLog, UsageLedger
from app.db.session import identity_session, system_session
from app.services import storage
from app.worker import ingestion, reindex, rescan
from app.worker.errors import RetryLater

HANDLERS = {"ingestion": ingestion, "reindex": reindex, "rescan": rescan}


@dataclass
class AI:
    """Every provider call of a test lands in one of these fakes."""

    providers: dict[str, FakeProvider] = field(default_factory=dict)

    def __getitem__(self, name: str) -> FakeProvider:
        return self.providers.setdefault(name, FakeProvider("test", name))

    def sent(self, name: str) -> str:
        return json.dumps([self[name].chats, self[name].embedded], ensure_ascii=False)


@pytest.fixture
def ai(monkeypatch, tmp_path) -> AI:
    fakes = AI()
    monkeypatch.setattr(catalog, "build_provider", lambda name, _settings: fakes[name])
    settings = get_settings().model_copy(
        update={"file_storage": "local", "local_storage_path": str(tmp_path), "blob_connection_string": ""}
    )
    service = storage.build_storage(settings)
    monkeypatch.setattr(storage, "get_storage", lambda: service)
    return fakes


@pytest.fixture
def gateway(ai) -> ModelGateway:
    return ModelGateway()


async def run_jobs(tenant_id: uuid.UUID) -> list[str]:
    """Run every due job once. Returns the reasons of the jobs that asked to wait."""
    waiting = []
    while True:
        async with identity_session() as db:
            job = await db.scalar(
                select(Job)
                .where(Job.tenant_id == tenant_id, Job.status == "queued", Job.type.in_(HANDLERS))
                .order_by(Job.created_at)
                .limit(1)
            )
            if job is None:
                return waiting
            job.status = "done"
            await db.commit()
        async with system_session(tenant_id) as db:
            try:
                await HANDLERS[job.type].handle(db, job.payload)
            except RetryLater as later:
                waiting.append(str(later))


async def retry_jobs(tenant_id: uuid.UUID) -> list[str]:
    """Run again the jobs that asked to wait."""
    async with identity_session() as db:
        await db.execute(
            update(Job).where(Job.tenant_id == tenant_id, Job.type.in_(HANDLERS)).values(status="queued")
        )
        await db.commit()
    return await run_jobs(tenant_id)


async def upload(client, org, text="Annual leave is 24 days for every employee.", **changes):
    """POST a document. Pass department=None for an organisation-wide one."""
    values = {"title": "Leave policy", "category": "HR", "department": "HR", "level": 1} | changes
    data = {
        "title": values["title"],
        "category_id": str(org.categories[values["category"]].id),
        "access_level": str(values["level"]),
    }
    if values["department"]:
        data["department_id"] = str(org.departments[values["department"]].id)
    file = values.get("file") or ("policy.txt", text.encode(), "text/plain")
    return await client.post("/api/documents/upload", data=data, files={"file": file})


async def add_document(client, org, *args, **changes) -> str:
    response = await upload(client, org, *args, **changes)
    assert response.status_code == 202, response.text
    await run_jobs(org.id)
    return response.json()["id"]


async def document(org, document_id) -> PolicyDocument:
    async with system_session(org.id) as db:
        return await db.get(PolicyDocument, uuid.UUID(document_id))


async def chunks(org, **filters) -> list[DocumentChunk]:
    async with system_session(org.id) as db:
        return list((await db.scalars(select(DocumentChunk).filter_by(**filters))).all())


async def events(org, event_type: str) -> int:
    async with system_session(org.id) as db:
        query = select(func.count()).select_from(SecurityAuditLog)
        return await db.scalar(query.where(SecurityAuditLog.event_type == event_type))


async def ledger(org) -> list[UsageLedger]:
    async with system_session(org.id) as db:
        return list((await db.scalars(select(UsageLedger).order_by(UsageLedger.created_at))).all())


async def spent(org, cost: str, department: str | None = None, user_id=None, **values) -> None:
    """Add a finished OpenAI charge."""
    async with system_session(org.id) as db:
        db.add(
            UsageLedger(
                tenant_id=org.id,
                department_id=org.departments[department].id if department else None,
                user_id=user_id,
                cost=cost,
                status="settled",
                **({"purpose": "question", "provider": "openai", "model": "m"} | values),
            )
        )
        await db.commit()


async def ask(client, message: str, **values) -> list[dict]:
    response = await client.post("/api/chat/stream", json={"message": message, "language": "en", **values})
    assert response.status_code == 200, response.text
    return [json.loads(line[6:]) for line in response.text.split("\n\n") if line]


def only(found: list[dict], type_: str) -> dict:
    matches = [event for event in found if event["type"] == type_]
    assert len(matches) == 1, found
    return matches[0]
