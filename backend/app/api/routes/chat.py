"""Chat stream and the user's own stored conversations."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.chat import ChatRequest, ConversationDetail, ConversationItem, StoredMessage
from app.core.rate_limiter import enforce_sliding_window_rpm
from app.core.security import AuthContext, get_current_auth
from app.db.session import get_db
from app.services import conversations
from app.services.agent_runtime import run_sentinel_agent_stream
from app.services.organisation import load_tenant_settings

router = APIRouter(prefix="/api/chat", tags=["chat"])


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")


@router.post("/stream")
async def stream_chat(
    payload: ChatRequest, auth: AuthContext = Depends(get_current_auth), db: AsyncSession = Depends(get_db)
) -> StreamingResponse:
    await enforce_sliding_window_rpm(auth.user_id, auth.tenant_id)
    settings = await load_tenant_settings(db, auth.tenant_id)
    language = payload.language or auth.language
    if language not in settings.languages:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This language is not allowed in your organisation.")
    if not payload.message.strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The message is empty.")
    if not settings.ready:
        raise HTTPException(status.HTTP_409_CONFLICT, "AI features are not set up yet.")
    conversation_id = payload.conversation_id if settings.chat_history else None
    if conversation_id and await conversations.get_own(db, auth, conversation_id) is None:
        raise _not_found()
    history = [] if settings.chat_history else [turn.model_dump() for turn in payload.history]
    # The stream opens its own session, so this one gives its connection back now.
    await db.commit()
    return StreamingResponse(
        run_sentinel_agent_stream(
            payload.message, auth, history, language=language, conversation_id=conversation_id
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/conversations")
async def list_conversations(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> list[ConversationItem]:
    rows = await conversations.list_own(db, auth, limit, offset)
    return [ConversationItem(id=row.id, title=row.title, created_at=row.created_at) for row in rows]


@router.get("/conversations/{conversation_id}")
async def read_conversation(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> ConversationDetail:
    row = await conversations.get_own(db, auth, conversation_id)
    if row is None:
        raise _not_found()
    messages = await conversations.list_messages(db, conversation_id)
    return ConversationDetail(
        id=row.id,
        title=row.title,
        created_at=row.created_at,
        messages=[StoredMessage(role=m.role, content=m.content, created_at=m.created_at) for m in messages],
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> None:
    if not await conversations.delete_own(db, auth, conversation_id):
        raise _not_found()
    await db.commit()
