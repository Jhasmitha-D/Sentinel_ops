"""Document list, upload, versions, archive and permanent delete."""

import asyncio
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.api.schemas.documents import DocumentItem, DocumentVersion, UploadAccepted
from app.core.rate_limiter import enforce_upload_rate
from app.core.security import AuthContext, get_current_auth, require_min_role, require_org_admin
from app.db.models import Account, Category, Department, PolicyDocument, User
from app.db.session import as_identity, get_db
from app.guardrails.artifact_scanner import CONTENT_TYPES, CheckedUpload, check_upload, read_limited
from app.services import ingestion, storage
from app.services.audit_proof import record_security_event
from app.services.organisation import load_tenant_settings
from app.services.retrieval import readable_documents

router = APIRouter(prefix="/api/documents", tags=["documents"])
require_admin = require_min_role("admin")


async def _deny(db: AsyncSession, auth: AuthContext, action: str, detail: str) -> HTTPException:
    await record_security_event(
        db=db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        event_type="RBAC_DENIED",
        severity="HIGH",
        details={"action": action},
    )
    await db.commit()
    return HTTPException(status.HTTP_403_FORBIDDEN, detail)


async def _check_manage(
    db: AsyncSession, auth: AuthContext, department_id: uuid.UUID | None, action: str
) -> None:
    """Department Admins manage only their departments. Organisation-wide documents need an organisation-wide Admin."""
    if auth.all_departments:
        return
    if department_id is None:
        raise await _deny(
            db, auth, action, "Only organisation-wide Admins may manage organisation-wide documents."
        )
    if department_id not in auth.departments:
        raise await _deny(db, auth, action, "You may manage documents only in your own departments.")


async def _find(db: AsyncSession, auth: AuthContext, document_id: uuid.UUID) -> PolicyDocument:
    """A document the Admin may see, by the id of any of its versions. Others look like they do not exist."""
    document = await db.scalar(
        select(PolicyDocument).where(PolicyDocument.id == document_id, readable_documents(auth))
    )
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return document


async def _read_upload(db: AsyncSession, auth: AuthContext, file: UploadFile) -> CheckedUpload:
    await enforce_upload_rate(auth.user_id)
    settings = await load_tenant_settings(db, auth.tenant_id)
    if not settings.ready:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Choose the AI mode, time zone and security email before uploading documents.",
        )
    data = await read_limited(file)
    # Parsing takes time, so it runs in a thread and other requests continue.
    return await asyncio.to_thread(check_upload, data, file.filename or "", file.content_type or "")


@router.get("")
async def list_documents(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    category_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    status_filter: str | None = Query(None, alias="status"),
    q: str | None = Query(None, max_length=255),
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> list[DocumentItem]:
    admin = auth.role == "admin"
    shown = PolicyDocument.is_current
    if admin:
        # An Admin also sees a newer version that is still being processed or has failed.
        current = aliased(PolicyDocument)
        newer = and_(
            PolicyDocument.status.in_(("queued", "held", "processing", "failed")),
            PolicyDocument.version
            > select(current.version)
            .where(current.document_group_id == PolicyDocument.document_group_id, current.is_current)
            .correlate(PolicyDocument)
            .scalar_subquery(),
        )
        shown = or_(PolicyDocument.is_current, newer)
    query = (
        select(PolicyDocument, Category.name.label("category_name"), Department.name.label("department_name"))
        .outerjoin(Category, Category.id == PolicyDocument.category_id)
        .outerjoin(Department, Department.id == PolicyDocument.department_id)
        .where(readable_documents(auth), shown)
        .order_by(PolicyDocument.created_at.desc(), PolicyDocument.id)
        .limit(limit)
        .offset(offset)
    )
    if not admin:
        query = query.where(PolicyDocument.status == "ready")
    elif status_filter != "archived":
        query = query.where(PolicyDocument.status != "archived")
    if status_filter:
        query = query.where(PolicyDocument.status == status_filter)
    if category_id:
        query = query.where(PolicyDocument.category_id == category_id)
    if department_id:
        query = query.where(PolicyDocument.department_id == department_id)
    if q:
        query = query.where(PolicyDocument.title.icontains(q, autoescape=True))
    return [
        DocumentItem(
            id=d.id,
            document_group_id=d.document_group_id,
            title=d.title,
            version=d.version,
            category_id=d.category_id,
            category_name=category_name,
            department_id=d.department_id,
            department_name=department_name,
            access_level=d.access_level,
            status=d.status,
            scan_status=d.scan_status,
            error=d.status_reason if admin else None,
            file_sha256=d.file_sha256,
            created_at=d.created_at,
        )
        for d, category_name, department_name in (await db.execute(query)).all()
    ]


@router.post("/upload", status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    title: str = Form(..., min_length=2, max_length=255),
    category_id: uuid.UUID = Form(...),
    access_level: int = Form(..., ge=1, le=3),
    department_id: uuid.UUID | None = Form(None),
    file: UploadFile = File(...),
    auth: AuthContext = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> UploadAccepted:
    await _check_manage(db, auth, department_id, "document_upload")
    if access_level > auth.max_access_level:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The access level is above your own.")
    for model, value, name in (
        (Category, category_id, "category"),
        (Department, department_id, "department"),
    ):
        if value and not await db.scalar(
            select(model.id).where(model.id == value, model.tenant_id == auth.tenant_id)
        ):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown {name}.")
    upload = await _read_upload(db, auth, file)
    document = await ingestion.create_document(
        db,
        auth,
        upload,
        file.filename or "",
        title=title.strip(),
        category_id=category_id,
        access_level=access_level,
        department_id=department_id,
    )
    await db.commit()
    return UploadAccepted(id=document.id, status=document.status)


@router.post("/{document_id}/versions", status_code=status.HTTP_202_ACCEPTED)
async def upload_version(
    document_id: uuid.UUID,
    file: UploadFile = File(...),
    auth: AuthContext = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> UploadAccepted:
    document = await _find(db, auth, document_id)
    await _check_manage(db, auth, document.department_id, "document_version")
    upload = await _read_upload(db, auth, file)
    # Locking the group's rows gives each upload its own version number.
    group = (
        PolicyDocument.tenant_id == auth.tenant_id,
        PolicyDocument.document_group_id == document.document_group_id,
    )
    rows = (await db.scalars(select(PolicyDocument).where(*group).with_for_update())).all()
    if any(row.status == "archived" for row in rows):
        raise HTTPException(status.HTTP_409_CONFLICT, "The document is archived.")
    version = await ingestion.create_document(
        db,
        auth,
        upload,
        file.filename or "",
        title=document.title,
        category_id=document.category_id,
        access_level=document.access_level,
        department_id=document.department_id,
        group_id=document.document_group_id,
        version=max(row.version for row in rows) + 1,
    )
    await db.commit()
    return UploadAccepted(id=version.id, status=version.status)


@router.get("/{document_id}/versions")
async def list_versions(
    document_id: uuid.UUID,
    auth: AuthContext = Depends(require_org_admin),
    db: AsyncSession = Depends(get_db),
) -> list[DocumentVersion]:
    document = await _find(db, auth, document_id)
    query = (
        select(PolicyDocument)
        .where(
            PolicyDocument.tenant_id == auth.tenant_id,
            PolicyDocument.document_group_id == document.document_group_id,
        )
        .order_by(PolicyDocument.version.desc())
    )
    rows = (await db.scalars(query)).all()
    people = select(User.id, Account.email).join(Account, Account.id == User.account_id)
    async with as_identity(db):
        found = await db.execute(
            people.where(User.tenant_id == auth.tenant_id, User.id.in_({row.uploaded_by for row in rows}))
        )
        emails = dict(found.all())
    return [
        DocumentVersion(
            id=row.id,
            version=row.version,
            is_current=row.is_current,
            status=row.status,
            scan_status=row.scan_status,
            file_sha256=row.file_sha256,
            uploaded_by=emails.get(row.uploaded_by),
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.get("/{document_id}/versions/{version}/file")
async def open_version(
    document_id: uuid.UUID,
    version: int,
    auth: AuthContext = Depends(require_org_admin),
    db: AsyncSession = Depends(get_db),
) -> Response:
    document = await _find(db, auth, document_id)
    row = await db.scalar(
        select(PolicyDocument).where(
            PolicyDocument.tenant_id == auth.tenant_id,
            PolicyDocument.document_group_id == document.document_group_id,
            PolicyDocument.version == version,
        )
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Version not found")
    if row.scan_status in ("infected", "pending"):
        raise HTTPException(status.HTTP_409_CONFLICT, "The file has not passed its checks.")
    try:
        data = await storage.read(row.storage_path)
    except storage.FileNotStored as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The file is no longer stored.") from exc
    await record_security_event(
        db=db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        event_type="DOCUMENT_VERSION_OPENED",
        severity="LOW",
        details={"document_id": str(row.id), "version": version},
        department_ids=[row.department_id] if row.department_id else [],
    )
    await db.commit()
    kind = row.storage_path.rsplit(".", 1)[-1]
    return Response(
        data,
        media_type=CONTENT_TYPES.get(kind, "application/octet-stream"),
        headers={
            "Content-Disposition": f'attachment; filename="document-v{version}.{kind}"',
            "Cache-Control": "no-store",
        },
    )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def archive_document(
    document_id: uuid.UUID,
    confirm: bool = False,
    auth: AuthContext = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> None:
    document = await _find(db, auth, document_id)
    await _check_manage(db, auth, document.department_id, "document_archive")
    if not confirm:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Confirm that you want to archive the document.")
    if document.status != "archived":
        await ingestion.archive_group(db, auth, document)
        await db.commit()


@router.delete("/{document_id}/permanent", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    confirm: bool = False,
    auth: AuthContext = Depends(require_org_admin),
    db: AsyncSession = Depends(get_db),
) -> None:
    document = await _find(db, auth, document_id)
    if not confirm:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Confirm that you want to delete the document permanently."
        )
    await ingestion.delete_group(db, auth, document)
    await db.commit()
