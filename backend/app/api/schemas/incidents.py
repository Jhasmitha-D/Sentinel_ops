import uuid
from datetime import datetime
from typing import Literal

from app.api.schemas.common import RequestModel, ResponseModel, Severity


class IncidentUpdate(RequestModel):
    status: Literal["open", "acknowledged", "closed"]


class IncidentItem(ResponseModel):
    id: uuid.UUID
    summary: str
    severity: Severity
    status: Literal["draft", "open", "acknowledged", "closed"]
    department_id: uuid.UUID | None
    department_name: str | None
    reporter_email: str | None
    email_status: Literal["queued", "sent", "failed"] | None
    created_at: datetime
    confirmed_at: datetime | None
