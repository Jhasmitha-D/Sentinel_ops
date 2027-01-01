import pytest

from app.db.models import TenantSetting
from app.db.session import system_session
from tests.ai_fixtures import add_document, chunks, ledger, retry_jobs, run_jobs, spent
from tests.test_documents import search


@pytest.fixture
async def admin(org):
    return await org.member("admin", all_departments=True, primary="HR")


async def switch(org, **settings):
    """Change the provider the way the settings service does."""
    from app.worker.queue import enqueue_job

    await org.set(**settings)
    async with system_session(org.id) as db:
        await enqueue_job(db, org.id, "reindex", {"tenant_id": str(org.id)})
        await db.commit()


async def state(org):
    async with system_session(org.id) as db:
        row = await db.get(TenantSetting, org.id)
        return row.reindex_status, row.reindex_message


async def test_switching_to_paid_keeps_the_old_index_until_the_new_one_is_ready(
    ai, org, admin, client_for, gateway, session_for
):
    await org.set(ai_mode="free", redact_before_openai=False)
    for number in range(3):
        await add_document(client_for(admin), org, f"Annual leave is {number + 20} days.")
    assert {c.embedding_provider for c in await chunks(org)} == {"gemini"}
    await switch(org, ai_mode="paid")
    await spent(org, "5")
    waiting = await run_jobs(org.id)
    assert len(waiting) == 1
    status, reason = await state(org)
    assert status == "paused"
    assert "organisation" in reason
    # The old index still answers, and personal data is removed even though redaction is off.
    assert len(await search(gateway, session_for, admin, "annual leave days joe@acme.com")) == 3
    assert "joe@acme.com" not in ai.sent("gemini")

    await org.set(monthly_cap_usd=100)
    assert await retry_jobs(org.id) == []
    assert await state(org) == ("idle", None)
    rows = await chunks(org)
    assert len(rows) == 3
    assert {(c.embedding_provider, c.is_current, c.vector_size) for c in rows} == {("openai", True, 1536)}
    assert all(c.embedding_768 is None for c in rows)
    used = len(ai["gemini"].embedded)
    assert len(await search(gateway, session_for, admin)) == 3
    assert len(ai["gemini"].embedded) == used
    assert {r.department_id for r in await ledger(org) if r.purpose == "reindex"} == {None}


async def test_switching_to_free_makes_no_paid_call(ai, org, admin, client_for, gateway, session_for):
    await add_document(client_for(admin), org)
    used = len(ai["openai"].embedded)
    await switch(org, ai_mode="free")
    # Searching the old index would need a paid call, so nothing is found until the new one is ready.
    assert await search(gateway, session_for, admin) == []
    await run_jobs(org.id)
    assert len(await search(gateway, session_for, admin)) == 1
    assert len(ai["openai"].embedded) == used


async def test_documents_added_during_a_reindex(ai, org, admin, client_for, gateway, session_for):
    await add_document(client_for(admin), org)
    await org.set(ai_mode="free")
    await add_document(client_for(admin), org, "Annual leave for interns is 10 days.")
    assert len(await search(gateway, session_for, admin)) == 1
    await switch(org)
    await run_jobs(org.id)
    await run_jobs(org.id)
    rows = await chunks(org)
    assert len(rows) == 2
    assert {c.embedding_provider for c in rows} == {"gemini"}


async def test_running_the_job_twice_changes_nothing(ai, org, admin, client_for):
    await add_document(client_for(admin), org)
    await switch(org, ai_mode="free")
    await switch(org)
    await run_jobs(org.id)
    before = {c.id for c in await chunks(org)}
    await retry_jobs(org.id)
    assert {c.id for c in await chunks(org)} == before
