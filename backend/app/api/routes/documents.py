"""Documents. Thread 2 owns this file."""

from fastapi import APIRouter

router = APIRouter(prefix="/api/documents", tags=["documents"])
