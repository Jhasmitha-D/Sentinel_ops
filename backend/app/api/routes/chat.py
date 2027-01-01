"""Chat. Thread 2 owns this file."""

from fastapi import APIRouter

router = APIRouter(prefix="/api/chat", tags=["chat"])
