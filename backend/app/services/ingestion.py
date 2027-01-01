"""Document processing, versions, re-indexing and rescans. Called by the routes and the worker."""

import logging
import uuid

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.model_gateway import AINotReadyError, ModelGateway
from app.core.providers.base import ProviderQuotaError
from app.core.providers.catalog import embedding_model
from app.core.security import AuthContext
from app.db.models import DocumentChunk, PolicyDocument, TenantSetting, User
from app.guardrails.artifact_scanner import CONTENT_TYPES, CheckedUpload
from app.services import storage
from app.services.audit_proof import record_security_event
from app.services.extraction import ExtractionError, chunk_text, extract_text, read_page_with_tesseract
from app.services.malware import ScannerUnavailable, scan_bytes
from app.services.organisation import load_tenant_settings
from app.services.retrieval import embedding_column
from app.services.spend import SpendLimitError
from app.worker.errors import RetryLater
from app.worker.queue import enqueue_job

logger = logging.getLogger(__name__)

HOLD_SECONDS = 600
LIMIT_SECONDS = 3600
SCANNER_DOWN = "The malware scanner is not available. The file is held and will be checked again."


async def create_document(
    db: AsyncSession,
    auth: AuthContext,
    upload: CheckedUpload,
    filename: str,
    *,
    title: str,
    category_id: uuid.UUID,
    access_level: int,
    department_id: uuid.UUID | None,
    group_id: uuid.UUID | None = None,
    version: int = 1,
) -> PolicyDocument:
    """Store the original file, add the document row and queue its processing. The caller commits."""
    document_id = uuid.uuid4()
    key = f"{auth.tenant_id}/{document_id}.{upload.kind}"
    await storage.save(key, upload.data)
    document = PolicyDocument(
        id=document_id,
        tenant_id=auth.tenant_id,
        document_group_id=group_id or uuid.uuid4(),
        version=version,
        # A new version replaces the current one only when it is ready to be searched.
        is_current=version == 1,
        title=title,
        filename=filename[-255:],
        content_type=CONTENT_TYPES[upload.kind],
        category_id=category_id,
        department_id=department_id,
        access_level=access_level,
        file_sha256=upload.sha256,
        storage_location=storage.get_storage().location,
        storage_path=key,
        status="queued",
        scan_status="pending",
        uploaded_by=auth.user_id,
    )
    db.add(document)
    await db.flush()
    await record_security_event(
        db=db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        event_type="DOCUMENT_UPLOADED",
        severity="LOW",
        details={"document_id": str(document_id), "version": version, "sha256": upload.sha256},
        department_ids=_departments(document),
    )
    await enqueue_job(db, auth.tenant_id, "ingestion", {"document_id": str(document_id)})
    return document


def _departments(document: PolicyDocument) -> list[uuid.UUID]:
    """Whose Analysts may see the audit entry. None for an organisation-wide document."""
    return [document.department_id] if document.department_id else []


async def _wait(db: AsyncSession, document: PolicyDocument, status: str, reason: str, seconds: int) -> None:
    """Show the Admin why the document waits, and put the job back without using up an attempt."""
    document.status = status
    document.status_reason = reason
    await db.commit()
    raise RetryLater(seconds, reason)


async def _fail(db: AsyncSession, document: PolicyDocument, reason: str) -> None:
    document.status = "failed"
    document.status_reason = reason
    await db.commit()


async def _reject_infected(db: AsyncSession, document: PolicyDocument) -> None:
    """Drop the file and everything made from it, and keep the row so the Admin sees why."""
    await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    document.status = "failed"
    document.scan_status = "infected"
    document.status_reason = "Malware was found, so the file was rejected."
    await record_security_event(
        db=db,
        tenant_id=document.tenant_id,
        user_id=document.uploaded_by,
        event_type="MALWARE_DETECTED",
        severity="HIGH",
        details={"document_id": str(document.id), "sha256": document.file_sha256},
        department_ids=_departments(document),
    )
    await storage.delete(document.storage_path)
    await db.commit()


def _chunks(
    document: PolicyDocument, rows: list[tuple[int, str]], vectors, provider: str, model: str, current: bool
):
    column = embedding_column(provider).key
    for (index, content), vector in zip(rows, vectors, strict=True):
        yield DocumentChunk(
            document_id=document.id,
            tenant_id=document.tenant_id,
            department_id=document.department_id,
            access_level=document.access_level,
            chunk_index=index,
            content=content,
            embedding_provider=provider,
            embedding_model=model,
            vector_size=len(vector),
            is_current=current,
            **{column: vector},
        )


async def _still_processing(db: AsyncSession, document_id: uuid.UUID) -> PolicyDocument | None:
    """Lock the document again. None when it was archived or deleted while it was being processed."""
    return await db.scalar(
        select(PolicyDocument)
        .where(PolicyDocument.id == document_id, PolicyDocument.status == "processing")
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def process_document(
    db: AsyncSession, document_id: uuid.UUID, gateway: ModelGateway | None = None
) -> None:
    """Scan, extract, chunk and embed one document. Safe to run again after a failure."""
    gateway = gateway or ModelGateway()
    document = await db.scalar(select(PolicyDocument).where(PolicyDocument.id == document_id))
    if document is None or document.status not in ("queued", "held", "processing"):
        return
    tenant_id, uploader = document.tenant_id, document.uploaded_by
    settings = await load_tenant_settings(db, tenant_id)
    data = await storage.read(document.storage_path)

    if not settings.malware_scan:
        if document.scan_status != "clean":
            document.scan_status = "not_scanned"
    elif document.scan_status != "clean":
        try:
            clean = await scan_bytes(data)
        except ScannerUnavailable:
            document.scan_status = "pending"
            await _wait(db, document, "held", SCANNER_DOWN, HOLD_SECONDS)
        if not clean:
            await _reject_infected(db, document)
            return
        document.scan_status = "clean"
    document.status, document.status_reason = "processing", None
    await db.commit()

    department = (
        await db.scalar(select(User.primary_department_id).where(User.id == uploader)) if uploader else None
    )
    await db.commit()
    kind = document.storage_path.rsplit(".", 1)[-1]
    pages: dict[bytes, str] = {}

    async def read_page(png: bytes) -> str:
        # Free mode always uses Tesseract, whatever was chosen earlier.
        if settings.ocr_provider == "tesseract" or settings.ai_mode != "paid":
            return await read_page_with_tesseract(png)
        if png not in pages:
            pages[png] = await gateway.read_page(png, settings.ocr_provider, tenant_id, department, uploader)
        return pages[png]

    try:
        provider = gateway.provider_name(settings)
        model = embedding_model(gateway.settings, provider)
        text = await extract_text(data, kind, read_page)
        rows = list(enumerate(chunk_text(text)))
        vectors = await gateway.embed_texts(
            [c for _, c in rows], tenant_id, "ingestion", department, uploader, expected_provider=provider
        )
    except ExtractionError as exc:
        if document := await _still_processing(db, document_id):
            await _fail(db, document, str(exc))
        return
    except (SpendLimitError, ProviderQuotaError, AINotReadyError) as exc:
        if document := await _still_processing(db, document_id):
            await _wait(db, document, "queued", f"Waiting: {exc}", LIMIT_SECONDS)
        return

    document = await _still_processing(db, document_id)
    if document is None:
        return
    await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
    db.add_all(_chunks(document, rows, vectors, provider, model, current=True))
    document.status = "ready"
    await _make_current(db, document)
    await db.commit()


async def _make_current(db: AsyncSession, document: PolicyDocument) -> None:
    """Switch the group to this version, unless a newer one is already in use."""
    group = (
        PolicyDocument.tenant_id == document.tenant_id,
        PolicyDocument.document_group_id == document.document_group_id,
    )
    others = list(
        (
            await db.scalars(
                select(PolicyDocument).where(*group, PolicyDocument.id != document.id).with_for_update()
            )
        ).all()
    )
    if any(other.version > document.version and other.status == "ready" for other in others):
        document.is_current = False
        await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
        return
    for other in others:
        other.is_current = False
    # Old versions keep their file, and lose their chunks so they can never be found by a search.
    old = [other.id for other in others if other.version < document.version]
    await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id.in_(old)))
    # The old row must stop being current before the new one starts, because only one may be.
    await db.flush()
    document.is_current = True


async def mark_failed(db: AsyncSession, document_id: uuid.UUID) -> None:
    """Called when the last attempt failed for an unexpected reason."""
    document = await db.get(PolicyDocument, document_id)
    if document and document.status in ("queued", "held", "processing"):
        await _fail(db, document, "The document could not be processed. Upload it again.")


async def _reindex_state(
    db: AsyncSession, tenant_id: uuid.UUID, status: str, reason: str | None = None
) -> None:
    await db.execute(
        update(TenantSetting)
        .where(TenantSetting.tenant_id == tenant_id)
        .values(reindex_status=status, reindex_message=reason)
    )
    await db.commit()


async def mark_reindex_failed(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    reason = "The search index could not be rebuilt. The previous search index stays in use."
    await _reindex_state(db, tenant_id, "paused", reason)


async def reindex_tenant(db: AsyncSession, tenant_id: uuid.UUID, gateway: ModelGateway | None = None) -> None:
    """Embed every current document with the chosen provider, then switch to the new index in one step."""
    gateway = gateway or ModelGateway()
    settings = await load_tenant_settings(db, tenant_id)
    if settings.ai_mode is None:
        await _reindex_state(db, tenant_id, "idle")
        return
    provider = gateway.provider_name(settings)
    model = embedding_model(gateway.settings, provider)
    await _reindex_state(db, tenant_id, "running")
    is_target = (DocumentChunk.embedding_provider == provider) & (DocumentChunk.embedding_model == model)
    searchable = (
        PolicyDocument.tenant_id == tenant_id,
        PolicyDocument.is_current,
        PolicyDocument.status == "ready",
    )
    missing = (
        select(PolicyDocument.id)
        .where(
            *searchable,
            ~select(DocumentChunk.id)
            .where(DocumentChunk.document_id == PolicyDocument.id, is_target)
            .exists(),
            select(DocumentChunk.id).where(DocumentChunk.document_id == PolicyDocument.id).exists(),
        )
        .order_by(PolicyDocument.created_at)
        .limit(1)
    )
    while document_id := await db.scalar(missing):
        latest = await load_tenant_settings(db, tenant_id)
        if gateway.provider_name(latest) != provider:
            return  # the Admin changed the provider again, and that change queued its own job
        query = (
            select(DocumentChunk.chunk_index, DocumentChunk.content)
            .where(DocumentChunk.document_id == document_id, DocumentChunk.is_current)
            .order_by(DocumentChunk.chunk_index)
        )
        rows = [(row.chunk_index, row.content) for row in (await db.execute(query)).all()]
        await db.commit()
        try:
            vectors = await gateway.embed_texts(
                [content for _, content in rows], tenant_id, "reindex", expected_provider=provider
            )
        except (SpendLimitError, ProviderQuotaError, AINotReadyError) as exc:
            await _reindex_state(db, tenant_id, "paused", f"{exc} The previous search index stays in use.")
            raise RetryLater(LIMIT_SECONDS, str(exc)) from exc
        document = await db.scalar(
            select(PolicyDocument).where(PolicyDocument.id == document_id, *searchable).with_for_update()
        )
        done = await db.scalar(
            select(func.count())
            .select_from(DocumentChunk)
            .where(DocumentChunk.document_id == document_id, is_target)
        )
        if document is not None and not done:
            db.add_all(_chunks(document, rows, vectors, provider, model, current=False))
        await db.commit()

    await db.execute(delete(DocumentChunk).where(DocumentChunk.tenant_id == tenant_id, ~is_target))
    await db.execute(
        update(DocumentChunk).where(DocumentChunk.tenant_id == tenant_id).values(is_current=True)
    )
    await _reindex_state(db, tenant_id, "idle")


async def rescan_tenant(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """Scan stored files that have no clean verdict yet. Used when the Admin turns scanning on."""
    settings = await load_tenant_settings(db, tenant_id)
    if not settings.malware_scan:
        return
    query = select(PolicyDocument.id).where(
        PolicyDocument.tenant_id == tenant_id, PolicyDocument.scan_status == "not_scanned"
    )
    for document_id in (await db.scalars(query)).all():
        document = await db.get(PolicyDocument, document_id)
        if document is None:
            continue
        try:
            clean = await scan_bytes(await storage.read(document.storage_path))
        except storage.FileNotStored:
            logger.warning("Document %s has no stored file", document_id)
            continue
        except ScannerUnavailable:
            raise RetryLater(HOLD_SECONDS, SCANNER_DOWN) from None
        if clean:
            document.scan_status = "clean"
            await db.commit()
        else:
            await _reject_infected(db, document)


async def archive_group(db: AsyncSession, auth: AuthContext, document: PolicyDocument) -> None:
    """Remove a document from search and lists. The files and versions stay."""
    group = (
        PolicyDocument.tenant_id == auth.tenant_id,
        PolicyDocument.document_group_id == document.document_group_id,
    )
    ids = list((await db.scalars(select(PolicyDocument.id).where(*group))).all())
    await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id.in_(ids)))
    await db.execute(update(PolicyDocument).where(*group).values(status="archived"))
    await _log_removal(db, auth, document, "DOCUMENT_ARCHIVED", "LOW")


async def delete_group(db: AsyncSession, auth: AuthContext, document: PolicyDocument) -> None:
    """Delete every version and its file. If a file cannot be deleted, the rows stay and the Admin can retry."""
    group = (
        PolicyDocument.tenant_id == auth.tenant_id,
        PolicyDocument.document_group_id == document.document_group_id,
    )
    rows = (await db.execute(select(PolicyDocument.id, PolicyDocument.storage_path).where(*group))).all()
    await _log_removal(db, auth, document, "DOCUMENT_DELETED", "MEDIUM")
    await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id.in_([row.id for row in rows])))
    await db.execute(delete(PolicyDocument).where(*group))
    for row in rows:
        await storage.delete(row.storage_path)


async def _log_removal(
    db: AsyncSession, auth: AuthContext, document: PolicyDocument, event_type: str, severity: str
) -> None:
    await record_security_event(
        db=db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        event_type=event_type,
        severity=severity,
        details={"document_id": str(document.id), "document_group_id": str(document.document_group_id)},
        department_ids=_departments(document),
    )
