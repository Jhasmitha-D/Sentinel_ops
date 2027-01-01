import uuid
from datetime import datetime
from typing import Any

from app.api.schemas.common import ResponseModel


class AuditLogItem(ResponseModel):
    id: uuid.UUID
    event_type: str
    severity: str
    user_email: str | None
    departments: list[str]
    playbook_used: str | None
    model_routed: str | None
    tools_invoked: list[str] | None
    proof_hash: str | None
    details: dict[str, Any] | None
    created_at: datetime
