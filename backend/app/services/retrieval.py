"""Document search. Permission filters run in the query, before similarity ranking."""

from typing import Any

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.model_gateway import ModelGateway
from app.core.providers import catalog
from app.core.security import AuthContext
from app.db.models import Category, DocumentChunk, PolicyDocument
from app.playbooks.loader import PLAYBOOKS
from app.services.organisation import load_tenant_settings

MAX_MATCHES = 5


def embedding_column(provider: str):
    return (
        DocumentChunk.embedding_1536
        if catalog.VECTOR_SIZES[provider] == 1536
        else DocumentChunk.embedding_768
    )


def readable_documents(auth: AuthContext) -> ColumnElement[bool]:
    """Design section 6.3: same organisation, granted or organisation-wide, and not above the user's level."""
    rules = [PolicyDocument.tenant_id == auth.tenant_id, PolicyDocument.access_level <= auth.max_access_level]
    if not auth.all_departments:
        rules.append(
            or_(
                PolicyDocument.department_id.is_(None),
                PolicyDocument.department_id.in_(list(auth.departments)),
            )
        )
    return and_(*rules)


async def _indexes(db: AsyncSession, auth: AuthContext, current: str) -> list[tuple[str, str]]:
    """The provider and model pairs to search: the current one, and an old index still being replaced.

    An old OpenAI index is not searched in Free mode, because that would be a paid call.
    An old LM Studio or Gemini index is used until the new one is ready.
    """
    query = (
        select(DocumentChunk.embedding_provider, DocumentChunk.embedding_model)
        .where(DocumentChunk.tenant_id == auth.tenant_id, DocumentChunk.is_current)
        .distinct()
    )
    found = [(row.embedding_provider, row.embedding_model) for row in (await db.execute(query)).all()]
    return [pair for pair in found if pair[0] == current or pair[0] != "openai"]


async def search_chunks(
    db: AsyncSession,
    auth: AuthContext,
    gateway: ModelGateway,
    question: str,
    category: str | None = None,
    playbook: str | None = None,
) -> list[dict[str, Any]]:
    settings = await load_tenant_settings(db, auth.tenant_id)
    current = gateway.provider_name(settings)
    filters = [
        readable_documents(auth),
        PolicyDocument.is_current,
        PolicyDocument.status == "ready",
        DocumentChunk.tenant_id == auth.tenant_id,
        DocumentChunk.is_current,
    ]
    if category:
        known = select(Category.id).where(
            Category.tenant_id == auth.tenant_id, func.lower(Category.name) == category.lower()
        )
        # A model may invent a category name; an unknown one is ignored rather than hiding every document.
        if category_id := await db.scalar(known):
            filters.append(PolicyDocument.category_id == category_id)
    if playbook in PLAYBOOKS and PLAYBOOKS[playbook].own_documents_only:
        filters.append(Category.playbook == playbook)

    found: list[tuple[float, dict[str, Any]]] = []
    indexes = await _indexes(db, auth, current)
    # Give the connection back before calling the provider. The session's row security stays in force.
    await db.commit()
    for provider, model in indexes:
        if model != catalog.embedding_model(gateway.settings, provider):
            continue
        vector = (
            await gateway.embed_texts(
                [question],
                auth.tenant_id,
                "question",
                auth.primary_department_id,
                auth.user_id,
                provider=provider,
                redact_all=provider != current,
            )
        )[0]
        distance = embedding_column(provider).cosine_distance(vector)
        threshold = catalog.similarity(gateway.settings, provider)
        query = (
            select(
                DocumentChunk.id,
                DocumentChunk.content,
                PolicyDocument.title,
                PolicyDocument.version,
                distance.label("distance"),
            )
            .join(PolicyDocument, PolicyDocument.id == DocumentChunk.document_id)
            .outerjoin(Category, Category.id == PolicyDocument.category_id)
            .where(
                *filters,
                DocumentChunk.embedding_provider == provider,
                DocumentChunk.embedding_model == model,
                distance <= 1 - threshold,
            )
            .order_by(distance)
            .limit(MAX_MATCHES)
        )
        for row in (await db.execute(query)).all():
            match = {
                "chunk_id": str(row.id),
                "content": row.content,
                "title": row.title,
                "version": row.version,
            }
            # Models score on different scales, so compare how far each match is above its own threshold.
            found.append(((1 - row.distance - threshold) / (1 - threshold), match))
    found.sort(key=lambda item: item[0], reverse=True)
    return [match for _, match in found[:MAX_MATCHES]]
