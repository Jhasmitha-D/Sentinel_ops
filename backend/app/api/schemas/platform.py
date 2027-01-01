import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field

from app.api.schemas.auth import Password
from app.api.schemas.common import Email, IdName, RequestModel, ResponseModel
from app.api.schemas.organisation import Limit, OrgUser

OrganisationName = Annotated[str, Field(min_length=2, max_length=200)]
Reason = Annotated[str, Field(min_length=3, max_length=1000)]
Terms = Annotated[str, Field(max_length=10_000)]


class PlatformLoginRequest(RequestModel):
    email: Email
    password: Password


class PlatformLoginResult(ResponseModel):
    status: Literal["ok", "mfa_required", "mfa_setup_required"]
    challenge: str | None = None


class PlatformMe(ResponseModel):
    id: uuid.UUID
    email: str


class OrganisationCreate(RequestModel):
    name: OrganisationName
    admin_email: Email
    contract_terms: Terms = ""


class OrganisationUpdate(RequestModel):
    name: OrganisationName | None = None
    status: Literal["active", "suspended"] | None = None
    contract_terms: Terms | None = None


class Organisation(ResponseModel):
    id: uuid.UUID
    name: str
    status: Literal["setup", "active", "suspended", "offboarded"]
    contract_terms: str
    offboarding_choice: Literal["export_then_delete", "delete_now", "keep_until"] | None
    keep_until: date | None
    created_at: datetime


class OffboardRequest(RequestModel):
    choice: Literal["export_then_delete", "delete_now", "keep_until"]
    keep_until: date | None = None
    reason: Reason
    confirm_name: str


class OrganisationUsers(ResponseModel):
    users: list[OrgUser]
    departments: list[IdName]


class CapRequest(RequestModel):
    monthly_usd: Limit


class OrganisationUsage(ResponseModel):
    id: uuid.UUID
    name: str
    used_usd: float
    limit_usd: float


class PlatformUsage(ResponseModel):
    cap_usd: float
    used_usd: float
    organisations: list[OrganisationUsage]


class AccessRequestCreate(RequestModel):
    tenant_id: uuid.UUID
    reason: Reason


class PlatformDocument(ResponseModel):
    id: uuid.UUID
    document_group_id: uuid.UUID
    title: str
    version: int
    category_id: uuid.UUID
    category_name: str
    department_id: uuid.UUID | None
    department_name: str | None
    access_level: int
    status: str
    scan_status: str
    error: str | None
    file_sha256: str
    created_at: datetime


class PlatformMessage(ResponseModel):
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime


class PlatformConversation(ResponseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    user_email: str
    messages: list[PlatformMessage]
