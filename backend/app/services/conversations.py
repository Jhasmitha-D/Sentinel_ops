"""Stored chat history. Used only when the organisation turned history on."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import AuthContext
from app.db.models import Conversation, Message

HISTORY_ENTRIES = 6
TITLE_LENGTH = 80


def _own(auth: AuthContext):
    return (Conversation.tenant_id == auth.tenant_id, Conversation.user_id == auth.user_id)


async def get_own(db: AsyncSession, auth: AuthContext, conversation_id: uuid.UUID) -> Conversation | None:
    return await db.scalar(select(Conversation).where(Conversation.id == conversation_id, *_own(auth)))


async def list_own(db: AsyncSession, auth: AuthContext, limit: int, offset: int) -> list[Conversation]:
    query = select(Conversation).where(*_own(auth)).order_by(Conversation.updated_at.desc(), Conversation.id)
    return list((await db.scalars(query.limit(limit).offset(offset))).all())


async def list_messages(db: AsyncSession, conversation_id: uuid.UUID) -> list[Message]:
    query = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at, Message.role.desc())
    )
    return list((await db.scalars(query)).all())


async def recent_turns(db: AsyncSession, conversation_id: uuid.UUID) -> list[dict[str, str]]:
    query = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc(), Message.role)
        .limit(HISTORY_ENTRIES)
    )
    rows = list((await db.scalars(query)).all())
    return [{"role": row.role, "content": row.content} for row in reversed(rows)]


async def store_turn(
    db: AsyncSession, auth: AuthContext, conversation_id: uuid.UUID, language: str, question: str, answer: str
) -> None:
    """Save one question and answer. Both texts must already have passed the output checks."""
    conversation = await get_own(db, auth, conversation_id)
    if conversation is None:
        conversation = Conversation(
            id=conversation_id, tenant_id=auth.tenant_id, user_id=auth.user_id, title=question[:TITLE_LENGTH]
        )
        db.add(conversation)
        await db.flush()
    conversation.updated_at = datetime.now(UTC)
    for role, content in (("user", question), ("assistant", answer)):
        db.add(
            Message(
                conversation_id=conversation_id,
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                role=role,
                content=content,
                language=language,
                created_at=datetime.now(UTC),
            )
        )


async def delete_own(db: AsyncSession, auth: AuthContext, conversation_id: uuid.UUID) -> bool:
    if await get_own(db, auth, conversation_id) is None:
        return False
    await db.execute(delete(Message).where(Message.conversation_id == conversation_id))
    await db.execute(delete(Conversation).where(Conversation.id == conversation_id, *_own(auth)))
    return True
