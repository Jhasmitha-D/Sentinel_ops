"""The data of an organisation that leaves: export, collection and deletion (design section 7)."""

import inspect
import io
import json
import uuid
import zipfile
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import AuthContext
from app.db.models import (
    AccessRequest,
    Account,
    ApprovedContact,
    AuditChainHead,
    AuditCheckpoint,
    Base,
    Category,
    CloudCost,
    Conversation,
    Department,
    DocumentChunk,
    Invite,
    Job,
    Message,
    PolicyDocument,
    SecurityAuditLog,
    SecurityIncident,
    Tenant,
    TenantSetting,
    UsageLedger,
    User,
    UserDepartment,
    utcnow,
)
from app.db.session import system_session
from app.services.audit_proof import record_security_event
from app.services.errors import NotFound
from app.services.identity import emails_of_users
from app.services.platform_auth import log_platform_event
from app.worker.queue import enqueue_job

# Time for the Admin to collect the export before the data is deleted.
COLLECTION_TIME = timedelta(days=30)
EXPORTED = (
    Tenant,
    TenantSetting,
    Department,
    Category,
    ApprovedContact,
    User,
    UserDepartment,
    PolicyDocument,
    CloudCost,
    SecurityIncident,
    SecurityAuditLog,
    UsageLedger,
)
NOTE = (
    "Each JSON file holds one kind of record. Original documents are in files/.\n"
    "Private chats are not included, because only their owner may read them.\n"
)


async def _storage(name: str, *args: Any) -> Any:
    from app.services import storage

    result = getattr(storage, name)(*args)
    return await result if inspect.isawaitable(result) else result


async def _current_decision(db: AsyncSession, tenant_id: uuid.UUID, decided_at: str) -> Tenant | None:
    """The organisation, if this job still belongs to the newest offboarding decision."""
    tenant = await db.get(Tenant, tenant_id, with_for_update=True)
    if tenant is None or tenant.status != "offboarded" or tenant.decided_at is None:
        return None
    return tenant if tenant.decided_at.isoformat() == decided_at else None


def _rows(items: list[Base]) -> list[dict[str, Any]]:
    return [{c.key: getattr(item, c.key) for c in item.__table__.columns} for item in items]


async def build_export(db: AsyncSession, tenant_id: uuid.UUID, decided_at: str) -> None:
    """db is an identity session. Organisation data is read through its own session."""
    tenant = await _current_decision(db, tenant_id, decided_at)
    if tenant is None or tenant.export_key:
        return
    emails = await emails_of_users(db, await db.scalars(select(User.id).where(User.tenant_id == tenant_id)))
    buffer = io.BytesIO()
    missing: list[str] = []
    async with system_session(tenant_id) as data:
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for model in EXPORTED:
                key = model.id if model is Tenant else model.tenant_id
                records = _rows(list(await data.scalars(select(model).where(key == tenant_id))))
                if model is User:
                    for record in records:
                        record["email"] = emails.get(record["id"])
                        del record["account_id"]
                archive.writestr(
                    f"{model.__tablename__}.json",
                    json.dumps(records, default=str, ensure_ascii=False, indent=2),
                )
            documents = await data.scalars(
                select(PolicyDocument).where(PolicyDocument.tenant_id == tenant_id)
            )
            for document in documents:
                if not document.storage_path:
                    continue
                safe_name = "".join(c if c.isalnum() or c in "._- " else "_" for c in document.filename)
                try:
                    content = await _storage("read", document.storage_path)
                except FileNotFoundError:
                    missing.append(str(document.id))
                    continue
                archive.writestr(f"files/{document.id}-v{document.version}-{safe_name}", content)
            archive.writestr("README.txt", NOTE)
            if missing:
                archive.writestr("missing-files.json", json.dumps(missing))
    key = f"exports/{tenant_id}/export.zip"
    await _storage("save", key, buffer.getvalue())
    tenant.export_key = key
    delete_on = utcnow() + COLLECTION_TIME
    await enqueue_job(
        db,
        None,
        "offboard_delete",
        {"tenant_id": str(tenant_id), "decided_at": decided_at},
        run_after=delete_on,
    )
    await enqueue_job(
        db,
        None,
        "email",
        {"kind": "export_ready", "tenant_id": str(tenant_id), "delete_on": f"{delete_on:%d %B %Y}"},
    )
    await record_security_event(
        db=db,
        tenant_id=tenant_id,
        user_id=None,
        event_type="EXPORT_READY",
        severity="MEDIUM",
        details={"missing_files": len(missing)},
        department_ids=[],
    )


async def read_export(auth: AuthContext) -> bytes:
    async with system_session(auth.tenant_id) as db:
        tenant = await db.get(Tenant, auth.tenant_id)
        if tenant is None or not tenant.export_key:
            raise NotFound("The export is not ready.")
        try:
            content = await _storage("read", tenant.export_key)
        except FileNotFoundError:
            raise NotFound("The export is not ready.") from None
        await record_security_event(
            db=db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            event_type="EXPORT_DOWNLOADED",
            severity="HIGH",
            department_ids=[],
        )
        await db.commit()
        return content


async def delete_organisation(db: AsyncSession, tenant_id: uuid.UUID, decided_at: str) -> None:
    """Remove files, rows and memberships. Safe to repeat after a failure half-way."""
    tenant = await _current_decision(db, tenant_id, decided_at)
    if tenant is None:
        return
    export_key = tenant.export_key
    async with system_session(tenant_id) as data:
        paths = set(
            await data.scalars(
                select(PolicyDocument.storage_path).where(PolicyDocument.tenant_id == tenant_id)
            )
        )
        for path in sorted({*paths, export_key or ""} - {""}):
            try:
                await _storage("delete", path)
            except FileNotFoundError:
                continue
        for model in (
            Message,
            Conversation,
            DocumentChunk,
            PolicyDocument,
            SecurityIncident,
            CloudCost,
            ApprovedContact,
            Category,
            SecurityAuditLog,
            AuditCheckpoint,
            AccessRequest,
        ):
            await data.execute(delete(model).where(model.tenant_id == tenant_id))
        await data.commit()
    members = select(User.id).where(User.tenant_id == tenant_id)
    account_ids = list(await db.scalars(select(User.account_id).where(User.tenant_id == tenant_id)))
    # Costs stay without a name, so the platform's monthly total stays correct.
    await db.execute(
        update(UsageLedger)
        .where(UsageLedger.tenant_id == tenant_id)
        .values(tenant_id=None, department_id=None, user_id=None)
    )
    await db.execute(delete(UserDepartment).where(UserDepartment.user_id.in_(members)))
    await db.execute(delete(Invite).where(Invite.tenant_id == tenant_id))
    await db.execute(delete(User).where(User.tenant_id == tenant_id))
    await db.execute(
        delete(Account).where(
            Account.id.in_(account_ids), ~select(User.id).where(User.account_id == Account.id).exists()
        )
    )
    await db.execute(delete(Department).where(Department.tenant_id == tenant_id))
    await db.execute(delete(TenantSetting).where(TenantSetting.tenant_id == tenant_id))
    await db.execute(delete(AuditChainHead).where(AuditChainHead.tenant_id == tenant_id))
    await db.execute(delete(Job).where(Job.tenant_id == tenant_id))
    log_platform_event(db, "ORGANISATION_DELETED", tenant=tenant, choice=tenant.offboarding_choice)
    await db.flush()
    await db.delete(tenant)
