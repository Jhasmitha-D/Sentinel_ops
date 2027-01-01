import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.common import IdName, Message, NameRequest
from app.api.schemas.organisation import (
    AccessDecision,
    AccessRequestItem,
    CategoryItem,
    CategoryRequest,
    CategoryUpdate,
    ContactItem,
    ContactRequest,
    Grants,
    InviteRequest,
    OrgSettings,
    OrgSpend,
    OrgUser,
    SettingsPatch,
    UserUpdate,
)
from app.core.security import (
    AuthContext,
    get_auth_during_offboarding,
    get_current_auth,
    require_min_role,
    require_org_admin,
)
from app.db.session import get_db
from app.services import membership, offboarding, organisation, platform
from app.services.errors import Forbidden
from app.services.membership import GrantSet

router = APIRouter(prefix="/api/organisation", tags=["organisation"])

OrgAdmin = Annotated[AuthContext, Depends(require_org_admin)]
Database = Annotated[AsyncSession, Depends(get_db)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


def grant_set(payload: Grants) -> GrantSet:
    return GrantSet(payload.all_departments, frozenset(payload.department_ids), payload.primary_department_id)


# People


@router.get("/users", response_model=list[OrgUser])
async def list_users(auth: OrgAdmin, db: Database, limit: Limit = 50, offset: Offset = 0) -> Any:
    return await membership.list_for_admin(db, auth, limit, offset)


@router.post("/users", status_code=201, response_model=OrgUser)
async def invite_user(payload: InviteRequest, auth: OrgAdmin, db: Database) -> Any:
    return await membership.invite_by_admin(db, auth, payload.email, payload.role, grant_set(payload))


@router.patch("/users/{user_id}", response_model=OrgUser)
async def update_user(user_id: uuid.UUID, payload: UserUpdate, auth: OrgAdmin, db: Database) -> Any:
    return await membership.update_by_admin(db, auth, user_id, payload.role, payload.status)


@router.put("/users/{user_id}/grants", response_model=OrgUser)
async def set_grants(user_id: uuid.UUID, payload: Grants, auth: OrgAdmin, db: Database) -> Any:
    return await membership.grant_by_admin(db, auth, user_id, grant_set(payload))


@router.post("/users/{user_id}/reset", status_code=202)
async def reset_user(user_id: uuid.UUID, auth: OrgAdmin, db: Database) -> Message:
    await membership.reset_by_admin(db, auth, user_id)
    return Message(message="A reset link is on its way to this person.")


# Departments and categories


@router.get("/departments", response_model=list[IdName])
async def list_departments(
    db: Database, auth: Annotated[AuthContext, Depends(require_min_role("admin"))]
) -> Any:
    return await organisation.list_departments(db, auth)


@router.post("/departments", status_code=201, response_model=IdName)
async def create_department(payload: NameRequest, auth: OrgAdmin, db: Database) -> Any:
    return await organisation.create_department(db, auth, payload.name)


@router.patch("/departments/{department_id}", response_model=IdName)
async def rename_department(
    department_id: uuid.UUID, payload: NameRequest, auth: OrgAdmin, db: Database
) -> Any:
    return await organisation.rename_department(db, auth, department_id, payload.name)


@router.delete("/departments/{department_id}", status_code=204)
async def delete_department(department_id: uuid.UUID, auth: OrgAdmin, db: Database) -> None:
    await organisation.delete_department(db, auth, department_id)


@router.get("/categories", response_model=list[CategoryItem])
async def list_categories(db: Database, auth: Annotated[AuthContext, Depends(get_current_auth)]) -> Any:
    return await organisation.list_categories(db, auth)


@router.post("/categories", status_code=201, response_model=CategoryItem)
async def create_category(payload: CategoryRequest, auth: OrgAdmin, db: Database) -> Any:
    return await organisation.create_category(db, auth, payload.name, payload.playbook)


@router.patch("/categories/{category_id}", response_model=CategoryItem)
async def update_category(
    category_id: uuid.UUID, payload: CategoryUpdate, auth: OrgAdmin, db: Database
) -> Any:
    return await organisation.update_category(db, auth, category_id, payload.name, payload.playbook)


@router.delete("/categories/{category_id}", status_code=204)
async def delete_category(category_id: uuid.UUID, auth: OrgAdmin, db: Database) -> None:
    await organisation.delete_category(db, auth, category_id)


# Approved work contacts


@router.get("/approved-contacts", response_model=list[ContactItem])
async def list_contacts(auth: OrgAdmin, db: Database) -> Any:
    return await organisation.list_contacts(db, auth)


@router.post("/approved-contacts", status_code=201, response_model=ContactItem)
async def add_contact(payload: ContactRequest, auth: OrgAdmin, db: Database) -> Any:
    return await organisation.add_contact(db, auth, payload.type, payload.value, payload.label)


@router.delete("/approved-contacts/{contact_id}", status_code=204)
async def remove_contact(contact_id: uuid.UUID, auth: OrgAdmin, db: Database) -> None:
    await organisation.remove_contact(db, auth, contact_id)


# Settings and spend


@router.get("/settings", response_model=OrgSettings)
async def get_settings(auth: OrgAdmin, db: Database) -> Any:
    return organisation.settings_view(await organisation.load_tenant_settings(db, auth.tenant_id))


@router.patch("/settings", response_model=OrgSettings)
async def patch_settings(payload: SettingsPatch, auth: OrgAdmin, db: Database) -> Any:
    return organisation.settings_view(
        await organisation.update_settings(
            db,
            auth,
            payload.changes(),
            confirm_ai_mode=payload.confirm_ai_mode,
            accept_gemini_warning=payload.accept_gemini_warning,
            scan_existing_files=payload.scan_existing_files,
        )
    )


@router.get("/spend", response_model=OrgSpend)
async def get_spend(auth: OrgAdmin, db: Database) -> Any:
    return await organisation.spend(db, auth)


# Platform access requests and the offboarding export


@router.get("/access-requests", response_model=list[AccessRequestItem])
async def list_access_requests(auth: OrgAdmin, db: Database, limit: Limit = 50, offset: Offset = 0) -> Any:
    return await platform.list_requests_for_organisation(db, auth, limit, offset)


@router.post("/access-requests/{request_id}", response_model=AccessRequestItem)
async def decide_access_request(
    request_id: uuid.UUID, payload: AccessDecision, auth: OrgAdmin, db: Database
) -> Any:
    return await platform.decide_request(
        db, auth, request_id, payload.decision == "approve", payload.expires_at
    )


@router.get("/export")
async def download_export(
    auth: Annotated[AuthContext, Depends(get_auth_during_offboarding)],
) -> Response:
    if not auth.is_org_admin:
        raise Forbidden("Only an organisation-wide Admin can do this.")
    return Response(
        await offboarding.read_export(auth),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="sentinelops-export.zip"'},
    )
