"""Chat requests and responses. Field names match frontend/src/types/api.ts."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.guardrails.input_guard import MAX_HISTORY_CHARS, MAX_MESSAGE_CHARS


class ChatTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_HISTORY_CHARS)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)
    language: Literal["en", "hi", "ta"] | None = None
    conversation_id: uuid.UUID | None = None
    history: list[ChatTurn] = Field(default_factory=list, max_length=6)


class ConversationItem(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime


class StoredMessage(BaseModel):
    role: str
    content: str
    created_at: datetime


class ConversationDetail(ConversationItem):
    messages: list[StoredMessage]
