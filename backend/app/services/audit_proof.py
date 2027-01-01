"""Tamper-evident audit log (design sections 7 and 26).

Each entry carries an HMAC-SHA-256 over its own fields and the hash of the entry before it, so a
changed, removed or reordered entry is detectable by anyone holding the key. This is tamper evidence.
It is not non-repudiation, because the key is shared by the server.
"""

import hashlib
import hmac
import json
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import AuditChainHead, AuditCheckpoint, SecurityAuditLog, User, UserDepartment, utcnow

GENESIS_HASH = "0" * 64
FORBIDDEN_DETAIL_WORDS = ("password", "token", "secret", "code", "cookie", "authorization", "api_key")


def _hmac(value: dict[str, Any]) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hmac.new(get_settings().audit_hmac_key.encode(), canonical.encode(), hashlib.sha256).hexdigest()


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def compute_execution_proof_hash(
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    playbook_used: str | None,
    model_routed: str | None,
    tools_invoked: list[str],
    cited_chunk_ids: list[str],
    user_query: str,
    final_response: str,
    previous_hash: str | None = None,
) -> str:
    """Keyed hash of one chat request. Pass it to record_security_event, which chains it."""
    return _hmac(
        {
            "tenant": str(tenant_id),
            "user": str(user_id),
            "playbook": playbook_used,
            "model": model_routed,
            "tools": list(tools_invoked),
            "chunks": [str(c) for c in cited_chunk_ids],
            "query_hash": _sha256(user_query),
            "response_hash": _sha256(final_response),
            "previous_hash": previous_hash or GENESIS_HASH,
        }
    )


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


def _clean_details(value: Any, tenant_id: uuid.UUID) -> Any:
    """Remove secrets and personal data. Plain identifiers stay, because Admins need them to trace events."""
    from app.guardrails.output_guard import sanitize_model_output

    if isinstance(value, dict):
        return {
            str(k): _clean_details(v, tenant_id)
            for k, v in value.items()
            if not any(word in str(k).lower() for word in FORBIDDEN_DETAIL_WORDS)
        }
    if isinstance(value, list | tuple | set | frozenset):
        return [_clean_details(v, tenant_id) for v in value]
    if value is None or isinstance(value, bool | int | float):
        return value
    text = str(value)
    return text if _is_uuid(text) else sanitize_model_output(text, tenant_id)[0]


def _entry_hash(row: dict[str, Any]) -> str:
    return _hmac(
        {
            "id": str(row["id"]),
            "tenant": str(row["tenant_id"]),
            "seq": row["seq"],
            "user": str(row["user_id"]) if row["user_id"] else None,
            "departments": [str(d) for d in row["department_ids"]],
            "event": row["event_type"],
            "severity": row["severity"],
            "playbook": row["playbook_used"],
            "model": row["model_routed"],
            "tools": row["tools_invoked"],
            "execution_hash": row["execution_hash"],
            "details": row["details"],
            "created_at": row["created_at"].isoformat(),
            "previous_hash": row["previous_hash"],
        }
    )


def _position_signature(kind: str, tenant_id: uuid.UUID, seq: int, last_hash: str) -> str:
    return _hmac({"kind": kind, "tenant": str(tenant_id), "seq": seq, "hash": last_hash})


async def department_snapshot(db: AsyncSession, user_id: uuid.UUID) -> list[uuid.UUID]:
    """The person's granted departments and primary department at this moment."""
    granted = await db.scalars(select(UserDepartment.department_id).where(UserDepartment.user_id == user_id))
    primary = await db.scalar(select(User.primary_department_id).where(User.id == user_id))
    return sorted(set(granted) | ({primary} if primary else set()))


async def record_security_event(
    *,
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID | None,
    event_type: str,
    severity: str = "LOW",
    playbook_used: str | None = None,
    model_routed: str | None = None,
    tools_invoked: list[str] | None = None,
    proof_hash: str | None = None,
    details: dict[str, Any] | None = None,
    department_ids: Iterable[uuid.UUID] | None = None,
) -> str:
    """Add one entry and return its final chained proof_hash.

    department_ids defaults to the person's own departments. Pass an empty list for organisation-level
    events, which only organisation-wide Admins may see.

    The entry is part of the caller's transaction, and other audit writers of the organisation wait
    until that transaction ends. Commit before any slow work such as a model call.
    """
    if department_ids is None:
        departments = await department_snapshot(db, user_id) if user_id else []
    else:
        departments = sorted(set(department_ids))
    clean = json.loads(json.dumps(_clean_details(details, tenant_id), default=str)) if details else None

    await db.execute(
        pg_insert(AuditChainHead)
        .values(
            tenant_id=tenant_id,
            seq=0,
            last_hash=GENESIS_HASH,
            signature=_position_signature("head", tenant_id, 0, GENESIS_HASH),
        )
        .on_conflict_do_nothing()
    )
    head = (
        await db.execute(
            select(AuditChainHead.seq, AuditChainHead.last_hash)
            .where(AuditChainHead.tenant_id == tenant_id)
            .with_for_update()
        )
    ).one()
    row: dict[str, Any] = {
        "id": uuid.uuid4(),
        "tenant_id": tenant_id,
        "seq": head.seq + 1,
        "user_id": user_id,
        "department_ids": departments,
        "event_type": event_type,
        "severity": severity,
        "playbook_used": playbook_used,
        "model_routed": model_routed,
        "tools_invoked": tools_invoked,
        "execution_hash": proof_hash,
        "previous_hash": head.last_hash,
        "details": clean,
        "created_at": utcnow(),
    }
    row["proof_hash"] = _entry_hash(row)
    await db.execute(insert(SecurityAuditLog).values(**row))
    await db.execute(
        update(AuditChainHead)
        .where(AuditChainHead.tenant_id == tenant_id)
        .values(
            seq=row["seq"],
            last_hash=row["proof_hash"],
            signature=_position_signature("head", tenant_id, row["seq"], row["proof_hash"]),
        )
    )
    return row["proof_hash"]


@dataclass(frozen=True)
class ChainCheck:
    valid: bool
    checked: int
    problem: str | None = None
    seq: int | None = None


async def verify_chain(db: AsyncSession, tenant_id: uuid.UUID) -> ChainCheck:
    """Check every kept entry. Needs system_session, because it must see all rows."""
    head = await db.get(AuditChainHead, tenant_id, populate_existing=True, with_for_update=True)
    if head is None:
        return ChainCheck(True, 0)
    if head.signature != _position_signature("head", tenant_id, head.seq, head.last_hash):
        return ChainCheck(False, 0, "The newest position was altered", head.seq)
    checkpoint = await db.scalar(
        select(AuditCheckpoint)
        .where(AuditCheckpoint.tenant_id == tenant_id)
        .order_by(AuditCheckpoint.last_seq.desc())
        .limit(1)
    )
    seq, last_hash = 0, GENESIS_HASH
    if checkpoint:
        seq, last_hash = checkpoint.last_seq, checkpoint.last_hash
        if checkpoint.signature != _position_signature("checkpoint", tenant_id, seq, last_hash):
            return ChainCheck(False, 0, "The retention checkpoint was altered", seq)
    checked = 0
    columns = SecurityAuditLog.__table__.c
    rows = await db.stream(
        select(*columns)
        .where(columns.tenant_id == tenant_id)
        .order_by(columns.seq)
        .execution_options(yield_per=500)
    )
    async for record in rows.mappings():
        row = dict(record)
        if row["seq"] != seq + 1 or row["previous_hash"] != last_hash:
            return ChainCheck(False, checked, "An entry is missing or out of order", seq + 1)
        if row["proof_hash"] != _entry_hash(row):
            return ChainCheck(False, checked, "An entry was altered", row["seq"])
        seq, last_hash = row["seq"], row["proof_hash"]
        checked += 1
    if (seq, last_hash) != (head.seq, head.last_hash):
        return ChainCheck(False, checked, "The newest entries are missing", seq + 1)
    return ChainCheck(True, checked)


def checkpoint_signature(tenant_id: uuid.UUID, seq: int, last_hash: str) -> str:
    return _position_signature("checkpoint", tenant_id, seq, last_hash)
