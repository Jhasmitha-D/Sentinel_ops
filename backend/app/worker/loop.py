"""The background worker: claims jobs with row locking, runs them, retries with growing delays."""

import asyncio
import contextlib
import importlib
import logging
import random
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from types import ModuleType

from sqlalchemy import or_, select, update

from app.db.models import Job, Tenant, utcnow
from app.db.session import identity_session, system_session
from app.worker.errors import PermanentFailure, RetryLater
from app.worker.queue import JOB_TYPES, enqueue_job

logger = logging.getLogger("sentinel.worker")

MAX_ATTEMPTS = 5
FIRST_RETRY_SECONDS = 30
HEARTBEAT_SECONDS = 60
LEASE = timedelta(minutes=5)
IDLE_SECONDS = 2


def _handler(job_type: str) -> ModuleType:
    if job_type not in JOB_TYPES:
        raise PermanentFailure(f"Unknown job type: {job_type}")
    return importlib.import_module(f"app.worker.{job_type}")


def _job_session(tenant_id: uuid.UUID | None):
    return system_session(tenant_id) if tenant_id else identity_session()


async def claim_job() -> Job | None:
    """Take the next due job. A job whose worker stopped is due again once its lease ends."""
    async with identity_session() as db:
        now = utcnow()
        job = await db.scalar(
            select(Job)
            .where(
                or_(
                    (Job.status == "queued") & (Job.run_after <= now),
                    (Job.status == "running") & (Job.locked_at < now - LEASE),
                )
            )
            .order_by(Job.run_after)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if job is None:
            return None
        job.status = "running"
        job.locked_at = now
        job.attempts += 1
        await db.commit()
        return job


async def _update(job: Job, **values: object) -> None:
    async with identity_session() as db:
        await db.execute(
            update(Job)
            .where(Job.id == job.id, Job.status == "running", Job.attempts == job.attempts)
            .values(**values)
        )
        await db.commit()


@asynccontextmanager
async def _heartbeat(job: Job) -> AsyncIterator[None]:
    async def beat() -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_SECONDS)
            await _update(job, locked_at=utcnow())

    task = asyncio.create_task(beat())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task


def _describe(error: Exception) -> str:
    """Only our own signals carry text that is safe to keep. Others could quote personal data."""
    if isinstance(error, RetryLater | PermanentFailure):
        return str(error)[:500]
    return type(error).__name__


async def run_job(job: Job) -> None:
    try:
        if job.attempts > MAX_ATTEMPTS:
            raise PermanentFailure("The worker stopped during every attempt.")
        handler = _handler(job.type)
        async with _heartbeat(job), _job_session(job.tenant_id) as db:
            await handler.handle(db, job.payload)
            await db.commit()
    except RetryLater as pause:
        await _update(
            job,
            status="queued",
            attempts=job.attempts - 1,
            run_after=utcnow() + timedelta(seconds=pause.delay_seconds),
            last_error=_describe(pause),
        )
        return
    except Exception as error:
        logger.error("Job %s %s failed on attempt %s: %s", job.type, job.id, job.attempts, _describe(error))
        if job.attempts < MAX_ATTEMPTS and not isinstance(error, PermanentFailure):
            delay = FIRST_RETRY_SECONDS * 2 ** (job.attempts - 1) * random.uniform(0.9, 1.1)  # noqa: S311
            await _update(
                job,
                status="queued",
                run_after=utcnow() + timedelta(seconds=delay),
                last_error=_describe(error),
            )
            return
        await _update(job, status="failed", last_error=_describe(error))
        await _report_failure(job)
        return
    await _update(job, status="done", last_error=None)


async def _report_failure(job: Job) -> None:
    """A handler may offer on_failed(db, payload), called once when the job is given up."""
    try:
        on_failed: Callable | None = getattr(_handler(job.type), "on_failed", None)
        if on_failed:
            async with _job_session(job.tenant_id) as db:
                await on_failed(db, job.payload)
                await db.commit()
    except Exception as problem:
        logger.error("Failure report for job %s failed: %s", job.id, type(problem).__name__)


async def schedule_daily_jobs() -> None:
    """Queue today's retention jobs. The dedupe key makes this safe to repeat on every replica."""
    today = utcnow().date().isoformat()
    async with identity_session() as db:
        await enqueue_job(db, None, "retention", {}, dedupe_key=f"retention:platform:{today}")
        for tenant_id in await db.scalars(select(Tenant.id)):
            await enqueue_job(
                db,
                tenant_id,
                "retention",
                {"tenant_id": str(tenant_id)},
                dedupe_key=f"retention:{tenant_id}:{today}",
            )
        await db.commit()


async def drain() -> int:
    """Run every due job, then return how many ran."""
    count = 0
    while job := await claim_job():
        await run_job(job)
        count += 1
    return count


async def run_forever(stop: asyncio.Event, workers: int = 2) -> None:
    async def scheduler() -> None:
        while not stop.is_set():
            try:
                await schedule_daily_jobs()
            except Exception as error:
                logger.error("Scheduling failed: %s", type(error).__name__)
            await _wait(stop, 900)

    async def work() -> None:
        while not stop.is_set():
            try:
                job = await claim_job()
                if job:
                    await run_job(job)
                    continue
            except Exception as error:
                logger.error("Worker loop error: %s", type(error).__name__)
            await _wait(stop, IDLE_SECONDS)

    await asyncio.gather(scheduler(), *(work() for _ in range(workers)))


async def _wait(stop: asyncio.Event, seconds: float) -> None:
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(stop.wait(), seconds)
