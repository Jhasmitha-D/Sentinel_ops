"""Adding background jobs. The job runs only if the caller's transaction commits."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Job, utcnow

# Each type is handled by app/worker/<type>.py, which exposes: async def handle(db, payload) -> None
JOB_TYPES = frozenset(
    {"ingestion", "reindex", "rescan", "email", "retention", "draft_expiry", "export", "offboard_delete"}
)


async def enqueue_job(
    db: AsyncSession,
    tenant_id: uuid.UUID | None,
    type: str,
    payload: dict[str, Any],
    run_after: datetime | None = None,
    *,
    dedupe_key: str | None = None,
) -> uuid.UUID:
    """Queue a job. With a dedupe_key, a second job with the same key is ignored.

    The handler receives system_session(tenant_id), or identity_session() when tenant_id is None.
    Never put passwords, tokens or message text in the payload.
    """
    if type not in JOB_TYPES:
        raise ValueError(f"Unknown job type: {type}")
    job_id = uuid.uuid4()
    await db.execute(
        insert(Job)
        .values(
            id=job_id,
            tenant_id=tenant_id,
            type=type,
            payload=payload,
            run_after=run_after or utcnow(),
            dedupe_key=dedupe_key,
        )
        .on_conflict_do_nothing()
    )
    return job_id
