import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.common import Severity
from app.api.schemas.incidents import IncidentItem, IncidentUpdate
from app.core.security import AuthContext, get_current_auth, require_min_role
from app.db.session import get_db
from app.services import incidents

router = APIRouter(prefix="/api/incidents", tags=["incidents"])

Database = Annotated[AsyncSession, Depends(get_db)]


@router.post("/{incident_id}/confirm", response_model=IncidentItem)
async def confirm(
    incident_id: uuid.UUID, db: Database, auth: Annotated[AuthContext, Depends(get_current_auth)]
) -> Any:
    return await incidents.confirm(db, auth, incident_id)


@router.post("/{incident_id}/cancel", status_code=204)
async def cancel(
    incident_id: uuid.UUID, db: Database, auth: Annotated[AuthContext, Depends(get_current_auth)]
) -> None:
    await incidents.cancel(db, auth, incident_id)


@router.get("", response_model=list[IncidentItem])
async def list_incidents(
    db: Database,
    auth: Annotated[AuthContext, Depends(require_min_role("analyst"))],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    status: Literal["open", "acknowledged", "closed"] | None = None,
    severity: Severity | None = None,
) -> Any:
    return await incidents.list_incidents(db, auth, limit, offset, status, severity)


@router.patch("/{incident_id}", response_model=IncidentItem)
async def update_incident(
    incident_id: uuid.UUID,
    payload: IncidentUpdate,
    db: Database,
    auth: Annotated[AuthContext, Depends(require_min_role("admin"))],
) -> Any:
    return await incidents.set_status(db, auth, incident_id, payload.status)
