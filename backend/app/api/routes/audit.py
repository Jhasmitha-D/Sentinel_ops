from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.audit import AuditLogItem
from app.api.schemas.common import Severity
from app.core.security import AuthContext, require_min_role
from app.db.session import get_db
from app.services import audit_log

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.get("/logs", response_model=list[AuditLogItem])
async def get_audit_logs(
    db: Annotated[AsyncSession, Depends(get_db)],
    auth: Annotated[AuthContext, Depends(require_min_role("analyst"))],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    event: Annotated[str | None, Query(max_length=60)] = None,
    severity: Severity | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Any:
    """proof_hash is tamper evidence: it chains each entry to the one before it."""
    return await audit_log.list_entries(db, auth, limit, offset, event, severity, date_from, date_to)
