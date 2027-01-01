import uuid
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.api.schemas.common import Email, IdName, Language, RequestModel, ResponseModel, Role

# Passwords are kept exactly as typed.
Password = Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=200)]
Token = Annotated[str, Field(min_length=20, max_length=200)]
Code = Annotated[str, Field(min_length=6, max_length=20)]


class LoginRequest(RequestModel):
    email: Email
    password: Password
    tenant_id: uuid.UUID | None = None


class SelectOrganisationRequest(RequestModel):
    challenge: Token
    tenant_id: uuid.UUID


class OrganisationChoice(ResponseModel):
    tenant_id: uuid.UUID
    name: str


class LoginResult(ResponseModel):
    """Tells the browser the next step. Session tokens are only ever in cookies."""

    status: Literal["ok", "choose_organisation", "mfa_required", "mfa_setup_required"]
    role: Role | None = None
    tenant_id: uuid.UUID | None = None
    challenge: str | None = None
    organisations: list[OrganisationChoice] | None = None


class MfaVerifyRequest(RequestModel):
    challenge: Token
    code: Code


class MfaSetupRequest(RequestModel):
    challenge: Token | None = None
    code: Code | None = None


class MfaSetupResult(ResponseModel):
    """secret and otpauth_uri when setup starts, recovery_codes once when it finishes."""

    secret: str | None = None
    otpauth_uri: str | None = None
    recovery_codes: list[str] | None = None


class InviteAcceptRequest(RequestModel):
    token: Token
    password: Password


class ForgotRequest(RequestModel):
    email: Email


class ResetRequest(RequestModel):
    token: Token
    password: Password


class ProfileUpdate(RequestModel):
    language: Language


class Me(ResponseModel):
    user_id: uuid.UUID
    tenant_id: uuid.UUID
    tenant_name: str
    tenant_status: Literal["setup", "active", "suspended", "offboarded"]
    email: str
    role: Role
    role_rank: int
    allowed_tools: list[str]
    allowed_playbooks: list[str]
    all_departments: bool
    departments: list[IdName]
    max_access_level: int
    language: Language
    languages: list[Language]
    ai_ready: bool
    chat_history: bool
    mfa_enabled: bool
