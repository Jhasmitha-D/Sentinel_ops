import asyncio
import sys
import types
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from app.core.rate_limiter import RateLimitExceeded, enforce_limit, enforce_sliding_window_rpm
from app.db.models import Conversation, Department, Job, RateEvent, SecurityAuditLog, utcnow
from app.db.session import identity_session, system_session
from app.services import email as email_service
from app.worker.errors import PermanentFailure, RetryLater
from app.worker.loop import MAX_ATTEMPTS, claim_job, drain, schedule_daily_jobs
from app.worker.queue import enqueue_job


@pytest.fixture
def handler(monkeypatch):
    """Replaces the rescan handler with one the test controls."""
    module = types.ModuleType("app.worker.rescan")
    module.calls, module.failed, module.error = [], [], None

    async def handle(db, payload):
        module.calls.append(payload)
        db.add(Department(tenant_id=payload["tenant_id"], name=f"Made {len(module.calls)}"))
        await db.flush()
        if module.error:
            raise module.error

    async def on_failed(db, payload):
        module.failed.append(payload)

    module.handle, module.on_failed = handle, on_failed
    monkeypatch.setitem(sys.modules, "app.worker.rescan", module)
    return module


async def add(org, **extra):
    async with system_session(org.id) as db:
        await enqueue_job(db, org.id, "rescan", {"tenant_id": str(org.id)}, **extra)
        await db.commit()


async def the_job() -> Job:
    async with identity_session() as db:
        return await db.scalar(select(Job))


async def make_due() -> None:
    async with identity_session() as db:
        await db.execute(update(Job).values(run_after=utcnow()))
        await db.commit()


async def made(org) -> int:
    async with system_session(org.id) as db:
        return await db.scalar(
            select(func.count()).select_from(Department).where(Department.name.startswith("Made"))
        )


async def test_job_runs_once_and_later_jobs_wait(org, handler):
    await add(org)
    await add(org, run_after=utcnow() + timedelta(hours=1))
    assert await drain() == 1 and len(handler.calls) == 1 and await made(org) == 1


async def test_two_workers_never_take_the_same_job(org, handler):
    for _ in range(6):
        await add(org)
    jobs = await asyncio.gather(*(claim_job() for _ in range(8)))
    ids = [j.id for j in jobs if j]
    assert len(ids) == len(set(ids)) == 6


async def test_retries_grow_then_the_job_fails_and_work_is_rolled_back(org, handler):
    handler.error = ValueError("secret bob@example.com")
    await add(org)
    delays = []
    for _ in range(MAX_ATTEMPTS):
        assert await drain() == 1
        job = await the_job()
        delays.append((job.run_after - utcnow()).total_seconds())
        await make_due()
    assert job.status == "failed" and len(handler.calls) == MAX_ATTEMPTS and len(handler.failed) == 1
    assert 25 < delays[0] < 35 and 50 < delays[1] < 70 and 200 < delays[3] < 270
    assert job.last_error == "ValueError" and await made(org) == 0
    assert await drain() == 0


async def test_retry_later_uses_no_attempt(org, handler):
    handler.error = RetryLater(600, "Scanner is not available")
    await add(org)
    for _ in range(7):
        await drain()
        await make_due()
    job = await the_job()
    assert (job.status, job.attempts, job.last_error) == ("queued", 0, "Scanner is not available")


async def test_permanent_failure_stops_at_once(org, handler):
    handler.error = PermanentFailure("No")
    await add(org)
    await drain()
    assert (await the_job()).status == "failed" and len(handler.failed) == 1


async def test_job_of_a_stopped_worker_is_taken_again(org, handler):
    await add(org)
    first = await claim_job()
    assert await claim_job() is None
    async with identity_session() as db:
        await db.execute(update(Job).values(locked_at=utcnow() - timedelta(minutes=6)))
        await db.commit()
    again = await claim_job()
    assert again.id == first.id and again.attempts == 2


async def test_dedupe_and_unknown_types(org, handler):
    for _ in range(3):
        await add(org, dedupe_key="same")
    assert await drain() == 1
    async with system_session(org.id) as db:
        with pytest.raises(ValueError, match="Unknown"):
            await enqueue_job(db, org.id, "os", {})


async def test_daily_retention_uses_separate_settings(org, database):
    await org.set(chat_retention_days=10, log_retention_days=20)
    person = await org.member()
    async with system_session(org.id) as db:
        for days in (5, 15):
            when = utcnow() - timedelta(days=days)
            db.add(Conversation(tenant_id=org.id, user_id=person.user.id, title=str(days), updated_at=when))
        await db.commit()
    await schedule_daily_jobs()
    await schedule_daily_jobs()
    assert await drain() == 2
    async with system_session(org.id) as db:
        assert (await db.scalars(select(Conversation.title))).all() == ["5"]


async def test_retention_keeps_a_broken_chain_as_evidence(org, database):
    from app.services.audit_proof import record_security_event
    from app.services.retention import apply_to_organisation

    async with system_session(org.id) as db:
        for _ in range(3):
            await record_security_event(db=db, tenant_id=org.id, user_id=None, event_type="X")
        await db.commit()
    async with database.begin() as connection:
        await connection.execute(
            update(SecurityAuditLog)
            .where(SecurityAuditLog.seq == 2)
            .values(created_at=utcnow() - timedelta(days=500))
        )
    async with system_session(org.id) as db:
        await apply_to_organisation(db, org.id)
        await db.commit()
        kinds = (await db.scalars(select(SecurityAuditLog.event_type).order_by(SecurityAuditLog.seq))).all()
    assert kinds == ["X", "X", "X", "AUDIT_CHAIN_BROKEN"]


# ---------------------------------------------------------------- rate limits


async def test_rate_limit_is_exact_under_parallel_requests(org):
    person = await org.member()
    await org.set(chat_rate_per_minute=5)
    results = await asyncio.gather(
        *(enforce_sliding_window_rpm(person.user.id, org.id) for _ in range(12)), return_exceptions=True
    )
    refused = [r for r in results if isinstance(r, RateLimitExceeded)]
    assert len(refused) == 7 and 1 <= int(refused[0].headers["Retry-After"]) <= 61
    await enforce_sliding_window_rpm((await org.member()).user.id, org.id)


async def test_window_slides(database):
    for _ in range(2):
        await enforce_limit("k", 2)
    with pytest.raises(RateLimitExceeded):
        await enforce_limit("k", 2)
    async with database.begin() as connection:
        await connection.execute(update(RateEvent).values(created_at=utcnow() - timedelta(seconds=61)))
    await enforce_limit("k", 2)


# ---------------------------------------------------------------- SMTP


class FakeServer:
    tls_offered = True

    def __init__(self, *args, **kwargs):
        self.log = FakeServer.log = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def ehlo(self):
        self.log.append("ehlo")

    def has_extn(self, name):
        return self.tls_offered

    def starttls(self, context):
        self.log.append("starttls")
        if not self.tls_offered:
            raise OSError("no TLS")

    def login(self, user, password):
        self.log.append("login")

    def send_message(self, message):
        self.log.append(message)


@pytest.mark.parametrize(
    "env,offered,sent",
    [("production", True, True), ("production", False, False), ("development", False, True)],
)
async def test_smtp_uses_tls_except_for_the_local_test_server(monkeypatch, env, offered, sent):
    from app.core.config import get_settings

    settings = get_settings()
    values = {"app_env": env, "smtp_host": "mail", "smtp_from": "a@example.com", "smtp_user": "u"}
    for name, value in values.items():
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(FakeServer, "tls_offered", offered)
    monkeypatch.setattr(email_service.smtplib, "SMTP", FakeServer)
    if not sent:
        with pytest.raises(OSError):
            await email_service.send(["b@example.com"], "Hi\nBcc: x@example.com", "Body")
        assert "login" not in FakeServer.log
        return
    await email_service.send(["b@example.com"], "Hi\nBcc: x@example.com", "Body")
    assert FakeServer.log[-1]["Subject"] == "Hi Bcc: x@example.com" and FakeServer.log[-1]["Bcc"] is None
    assert ("starttls" in FakeServer.log) is offered
