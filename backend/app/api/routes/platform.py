import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api import cookies
from app.api.schemas.auth import MfaSetupResult, MfaVerifyRequest, Token
from app.api.schemas.common import Message, RequestModel
from app.api.schemas.organisation import AccessRequestItem, Grants, OrgUser
from app.api.schemas.platform import (
    AccessRequestCreate,
    CapRequest,
    OffboardRequest,
    Organisation,
    OrganisationCreate,
    OrganisationUpdate,
    OrganisationUsers,
    PlatformConversation,
    PlatformDocument,
    PlatformLoginRequest,
    PlatformLoginResult,
    PlatformMe,
    PlatformUsage,
)
from app.services import platform, platform_auth
from app.services.membership import GrantSet
from app.services.platform_auth import PlatformAuth, get_platform_auth

router = APIRouter(prefix="/api/platform", tags=["platform"])

Admin = Annotated[PlatformAuth, Depends(get_platform_auth)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


class PlatformMfaSetupRequest(RequestModel):
    challenge: Token
    code: str | None = None


# Sign-in


@router.post("/auth/login", response_model_exclude_none=True)
async def login(payload: PlatformLoginRequest, request: Request) -> PlatformLoginResult:
    status, challenge = await platform_auth.login(
        payload.email, payload.password, cookies.client_address(request)
    )
    return PlatformLoginResult(status=status, challenge=challenge)


@router.post("/auth/mfa/verify", response_model_exclude_none=True)
async def mfa_verify(payload: MfaVerifyRequest, response: Response) -> PlatformLoginResult:
    cookies.set_platform_session(response, await platform_auth.verify(payload.challenge, payload.code))
    return PlatformLoginResult(status="ok")


@router.post("/auth/mfa/setup", response_model_exclude_none=True)
async def mfa_setup(payload: PlatformMfaSetupRequest, response: Response) -> MfaSetupResult:
    if payload.code is None:
        secret, uri = await platform_auth.start_setup(payload.challenge)
        return MfaSetupResult(secret=secret, otpauth_uri=uri)
    token, codes = await platform_auth.finish_setup(payload.challenge, payload.code)
    cookies.set_platform_session(response, token)
    return MfaSetupResult(recovery_codes=codes)


@router.post("/auth/logout")
async def logout(auth: Admin, response: Response) -> Message:
    await platform_auth.logout(auth)
    cookies.clear_platform_session(response)
    return Message(message="Signed out.")


@router.get("/auth/me", response_model=PlatformMe)
async def me(auth: Admin) -> Any:
    return auth


# Organisations


@router.get("/organisations", response_model=list[Organisation])
async def list_organisations(auth: Admin, limit: Limit = 50, offset: Offset = 0) -> Any:
    return await platform.list_organisations(limit, offset)


@router.post("/organisations", status_code=201, response_model=Organisation)
async def create_organisation(payload: OrganisationCreate, auth: Admin) -> Any:
    return await platform.create_organisation(auth, payload.name, payload.admin_email, payload.contract_terms)


@router.patch("/organisations/{tenant_id}", response_model=Organisation)
async def update_organisation(tenant_id: uuid.UUID, payload: OrganisationUpdate, auth: Admin) -> Any:
    return await platform.update_organisation(
        auth, tenant_id, payload.name, payload.status, payload.contract_terms
    )


@router.post("/organisations/{tenant_id}/offboard", response_model=Organisation)
async def offboard(tenant_id: uuid.UUID, payload: OffboardRequest, auth: Admin) -> Any:
    return await platform.offboard(
        auth, tenant_id, payload.choice, payload.keep_until, payload.reason, payload.confirm_name
    )


@router.get("/organisations/{tenant_id}/users", response_model=OrganisationUsers)
async def organisation_users(tenant_id: uuid.UUID, auth: Admin) -> Any:
    return await platform.organisation_users(tenant_id)


@router.put("/organisations/{tenant_id}/users/{user_id}/grants", response_model=OrgUser)
async def set_grants(tenant_id: uuid.UUID, user_id: uuid.UUID, payload: Grants, auth: Admin) -> Any:
    grants = GrantSet(
        payload.all_departments, frozenset(payload.department_ids), payload.primary_department_id
    )
    return await platform.set_grants(auth, tenant_id, user_id, grants)


# Cap and usage


@router.put("/cap", response_model=PlatformUsage)
async def set_cap(payload: CapRequest, auth: Admin) -> Any:
    await platform.set_cap(auth, payload.monthly_usd)
    return await platform.usage()


@router.get("/usage", response_model=PlatformUsage)
async def get_usage(auth: Admin) -> Any:
    return await platform.usage()


# Access to content, only after an organisation-wide Admin approves


@router.get("/access-requests", response_model=list[AccessRequestItem])
async def list_access_requests(auth: Admin, limit: Limit = 50, offset: Offset = 0) -> Any:
    return await platform.list_my_requests(auth, limit, offset)


@router.post("/access-requests", status_code=201, response_model=AccessRequestItem)
async def request_access(payload: AccessRequestCreate, auth: Admin) -> Any:
    return await platform.request_access(auth, payload.tenant_id, payload.reason)


@router.get("/organisations/{tenant_id}/documents", response_model=list[PlatformDocument])
async def view_documents(tenant_id: uuid.UUID, auth: Admin, limit: Limit = 50, offset: Offset = 0) -> Any:
    return await platform.view_documents(auth, tenant_id, limit, offset)


@router.get("/organisations/{tenant_id}/conversations", response_model=list[PlatformConversation])
async def view_conversations(tenant_id: uuid.UUID, auth: Admin, limit: Limit = 50, offset: Offset = 0) -> Any:
    return await platform.view_conversations(auth, tenant_id, limit, offset)
