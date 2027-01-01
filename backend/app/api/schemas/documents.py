"""Document responses. Field names match frontend/src/types/api.ts."""

import uuid
from datetime import datetime

from pydantic import BaseModel


class DocumentItem(BaseModel):
    id: uuid.UUID
    document_group_id: uuid.UUID
    title: str
    version: int
    category_id: uuid.UUID | None
    category_name: str | None
    department_id: uuid.UUID | None
    department_name: str | None
    access_level: int
    status: str
    scan_status: str
    error: str | None
    file_sha256: str
    created_at: datetime


class UploadAccepted(BaseModel):
    id: uuid.UUID
    status: str


class DocumentVersion(BaseModel):
    id: uuid.UUID
    version: int
    is_current: bool
    status: str
    scan_status: str
    file_sha256: str
    uploaded_by: str | None
    created_at: datetime
