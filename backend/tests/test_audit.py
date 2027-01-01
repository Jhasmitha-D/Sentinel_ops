import asyncio
import uuid

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import ProgrammingError

from app.db.models import AuditCheckpoint, SecurityAuditLog
from app.db.session import system_session
from app.services.audit_proof import compute_execution_proof_hash, record_security_event, verify_chain
from app.services.retention import expire_audit_entries


async def write(org, count=1, **values):
    async with system_session(org.id) as db:
        for _ in range(count):
            proof = await record_security_event(
                db=db, tenant_id=org.id, **({"user_id": None, "event_type": "TEST"} | values)
            )
        await db.commit()
    return proof


async def check(org):
    async with system_session(org.id) as db:
        return await verify_chain(db, org.id)


def proof(**changes):
    values = {
        "tenant_id": uuid.UUID(int=1),
        "user_id": uuid.UUID(int=2),
        "playbook_used": "hr_policy",
        "model_routed": "m",
        "tools_invoked": ["search_policy_docs"],
        "cited_chunk_ids": ["c1"],
        "user_query": "q",
        "final_response": "a",
    }
    return compute_execution_proof_hash(**(values | changes))


def test_execution_proof_depends_on_every_field_and_the_key(monkeypatch):
    from app.core.config import get_settings

    assert proof() == proof() and len(proof()) == 64
    changes = [
        {"user_query": "other"},
        {"final_response": "other"},
        {"tools_invoked": []},
        {"cited_chunk_ids": []},
        {"model_routed": "n"},
        {"previous_hash": "f" * 64},
    ]
    assert len({proof(**c) for c in changes} | {proof()}) == 7
    before = proof()
    monkeypatch.setattr(get_settings(), "audit_hmac_key", "another-key-that-is-long-enough-000000")
    assert proof() != before


async def test_returned_proof_is_the_chained_one(org):
    returned = await write(org, proof_hash="a" * 64)
    async with system_session(org.id) as db:
        entry = await db.scalar(select(SecurityAuditLog))
    assert returned == entry.proof_hash != "a" * 64 and entry.execution_hash == "a" * 64


@pytest.mark.parametrize(
    "tamper",
    [
        "UPDATE security_audit_logs SET severity = 'HIGH' WHERE seq = 3",
        "UPDATE security_audit_logs SET details = '{\"n\": 2}' WHERE seq = 3",
        "UPDATE security_audit_logs SET department_ids = ARRAY[gen_random_uuid()] WHERE seq = 3",
        "DELETE FROM security_audit_logs WHERE seq = 3",
        "DELETE FROM security_audit_logs WHERE seq = 5",
        "DELETE FROM security_audit_logs WHERE seq = 1",
        "UPDATE audit_chain_heads SET seq = 4",
    ],
)
async def test_tampering_is_detected(org, database, tamper):
    await write(org, 5, details={"n": 1, "ratio": 0.25, "text": "வணக்கம்"})
    assert (await check(org)).valid and (await check(org)).checked == 5
    async with database.begin() as connection:
        await connection.execute(text(tamper))
    assert not (await check(org)).valid


async def test_parallel_writers_keep_one_chain(org):
    await asyncio.gather(*(write(org, 3) for _ in range(8)))
    result = await check(org)
    assert result.valid and result.checked == 24


async def test_retention_keeps_a_checkpoint(org, database):
    await write(org, 6)
    async with database.begin() as connection:
        # Written as old entries would be: the clock is moved, so the hashes are made again below.
        await connection.execute(text("DELETE FROM security_audit_logs"))
        await connection.execute(text("DELETE FROM audit_chain_heads"))
    from datetime import timedelta
    from unittest.mock import patch

    from app.db.models import utcnow

    with patch("app.services.audit_proof.utcnow", lambda: utcnow() - timedelta(days=400)):
        await write(org, 4)
    await write(org, 2)
    async with system_session(org.id) as db:
        assert await expire_audit_entries(db, org.id, 365) == 4
        await db.commit()
    result = await check(org)
    assert result.valid and result.checked == 2
    async with database.begin() as connection:
        await connection.execute(text("UPDATE audit_checkpoints SET last_seq = 3"))
    assert not (await check(org)).valid
    async with system_session(org.id) as db:
        assert (await db.scalar(select(AuditCheckpoint))).removed_count == 4


async def test_details_hold_no_secrets_or_personal_data(org):
    document_id = uuid.uuid4()
    await write(
        org,
        details={
            "password": "hunter2",
            "nested": {"reset_token": "abc", "note": "mail bob@example.com"},
            "document_id": document_id,
        },
    )
    async with system_session(org.id) as db:
        details = (await db.scalar(select(SecurityAuditLog))).details
    assert details["document_id"] == str(document_id)
    assert "hunter2" not in str(details) and "abc" not in str(details) and "bob@" not in str(details)


async def test_application_cannot_change_entries(org, session_for):
    await write(org)
    admin = await org.member("admin", all_departments=True)
    async with session_for(admin) as db:
        with pytest.raises(ProgrammingError, match="permission denied"):
            await db.execute(update(SecurityAuditLog).values(severity="HIGH"))


# ---------------------------------------------------------------- who sees what


async def test_visibility_by_department(org, client_for):
    hr, it = org.departments["HR"].id, org.departments["IT"].id
    await write(org, event_type="ONLY_HR", department_ids=[hr])
    await write(org, event_type="HR_AND_IT", department_ids=[hr, it])
    await write(org, event_type="NO_DEPARTMENT", department_ids=[])

    async def seen(role, **grants):
        response = await client_for(await org.member(role, **grants)).get("/api/audit/logs")
        return {e["event_type"] for e in response.json()}

    assert await seen("analyst", departments=("HR",)) == {"ONLY_HR", "HR_AND_IT"}
    assert await seen("analyst", departments=("IT",)) == {"HR_AND_IT"}
    assert await seen("analyst") == set()
    assert await seen("analyst", all_departments=True) == {"ONLY_HR", "HR_AND_IT"}
    assert await seen("admin", departments=("IT",)) == {"HR_AND_IT"}
    assert await seen("admin", all_departments=True) == {"ONLY_HR", "HR_AND_IT", "NO_DEPARTMENT"}


async def test_row_security_hides_entries_without_a_department(org, session_for):
    await write(org, event_type="NO_DEPARTMENT", department_ids=[])
    for member in (
        await org.member("viewer", all_departments=True),
        await org.member("analyst", all_departments=True),
        await org.member("admin", ("HR",)),
    ):
        async with session_for(member) as db:
            assert (await db.scalars(select(SecurityAuditLog))).all() == []


async def test_snapshot_stays_after_grants_change(org, client_for):
    person = await org.member("viewer", ("HR", "IT"))
    await write(org, user_id=person.user.id, event_type="ACTION")
    admin = client_for(await org.member("admin", all_departments=True))
    await admin.put(
        f"/api/organisation/users/{person.user.id}/grants",
        json={"department_ids": [str(org.departments["Finance"].id)]},
    )
    entry = (await admin.get("/api/audit/logs", params={"event": "ACTION"})).json()[0]
    assert entry["departments"] == ["HR", "IT"] and entry["user_email"] == person.email


async def test_filters_and_paging(org, client_for):
    await write(org, 3, event_type="A", severity="LOW")
    await write(org, 2, event_type="B", severity="HIGH")
    client = client_for(await org.member("admin", all_departments=True))

    async def count(**params):
        return len((await client.get("/api/audit/logs", params=params)).json())

    assert await count(event="A") == 3
    assert await count(severity="HIGH") == 2
    assert await count(limit=2) == 2 and await count(limit=50, offset=4) == 1
    assert await count(date_to="2020-01-01") == 0 and await count(date_from="2020-01-01") == 5
    assert (await client.get("/api/audit/logs", params={"limit": 201})).status_code == 400
