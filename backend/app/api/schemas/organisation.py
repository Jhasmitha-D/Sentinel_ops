import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.api.schemas.common import Email, IdName, Language, Name, Playbook, RequestModel, ResponseModel, Role
from app.services.organisation import RedactionType, TenantSettings

Limit = Annotated[Decimal, Field(ge=0, le=100_000, decimal_places=6)]
Days = Annotated[int, Field(ge=1, le=3650)]


class Grants(RequestModel):
    all_departments: bool = False
    department_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)
    primary_department_id: uuid.UUID | None = None


class InviteRequest(Grants):
    email: Email
    role: Role


class UserUpdate(RequestModel):
    role: Role | None = None
    status: Literal["active", "disabled"] | None = None


class OrgUser(ResponseModel):
    id: uuid.UUID
    email: str
    role: Role
    status: Literal["invited", "active", "disabled"]
    all_departments: bool
    department_ids: list[uuid.UUID]
    primary_department_id: uuid.UUID | None
    created_at: datetime


class CategoryRequest(RequestModel):
    name: Name
    playbook: Playbook = "general_policy"


class CategoryUpdate(RequestModel):
    name: Name | None = None
    playbook: Playbook | None = None


class CategoryItem(IdName):
    playbook: Playbook


class ContactRequest(RequestModel):
    type: Literal["email", "phone"]
    value: str = Field(min_length=3, max_length=320)
    label: str = Field(default="", max_length=200)


class ContactItem(ResponseModel):
    id: uuid.UUID
    type: Literal["email", "phone"]
    value: str
    label: str
    created_at: datetime


class SettingsPatch(RequestModel):
    ai_mode: Literal["free", "paid"] | None = None
    free_provider: Literal["gemini", "lm_studio"] | None = None
    ocr_provider: Literal["tesseract", "azure", "openai"] | None = None
    safety_check: bool | None = None
    malware_scan: bool | None = None
    chat_history: bool | None = None
    google_login: bool | None = None
    citations: bool | None = None
    mfa_policy: Literal["off", "admins", "everyone"] | None = None
    redaction: list[RedactionType] | None = None
    redact_before_openai: bool | None = None
    log_retention_days: Days | None = None
    chat_retention_days: Days | None = None
    role_access_levels: dict[Role, Annotated[int, Field(ge=1, le=3)]] | None = None
    chat_rate_per_minute: Annotated[int, Field(ge=1, le=1000)] | None = None
    lockout_attempts: Annotated[int, Field(ge=1, le=100)] | None = None
    lockout_minutes: Annotated[int, Field(ge=1, le=1440)] | None = None
    spend_mode: Literal["department", "department_user"] | None = None
    daily_limit_usd: Limit | None = None
    monthly_cap_usd: Limit | None = None
    incident_roles: list[Role] | None = None
    security_emails: Annotated[list[Email], Field(min_length=1, max_length=20)] | None = None
    timezone: str | None = Field(default=None, max_length=64)
    languages: Annotated[list[Language], Field(min_length=1)] | None = None
    default_language: Language | None = None
    # Confirmations; not stored as settings
    confirm_ai_mode: bool = False
    accept_gemini_warning: bool = False
    scan_existing_files: bool | None = None

    @field_validator("redaction", "incident_roles", "security_emails", "languages")
    @classmethod
    def _no_repeats(cls, value: list[Any] | None) -> list[Any] | None:
        return None if value is None else list(dict.fromkeys(value))

    @model_validator(mode="after")
    def _no_nulls(self) -> "SettingsPatch":
        empty = [f for f in self.model_fields_set if f != "scan_existing_files" and getattr(self, f) is None]
        if empty:
            raise ValueError(f"These settings cannot be empty: {', '.join(sorted(empty))}")
        return self

    def changes(self) -> dict[str, Any]:
        confirmations = {"confirm_ai_mode", "accept_gemini_warning", "scan_existing_files"}
        return {name: getattr(self, name) for name in self.model_fields_set - confirmations}


class OrgSettings(TenantSettings):
    ai_ready: bool
    missing_setup: list[Literal["ai_mode", "timezone", "security_emails"]]
    lm_studio_available: bool


class AccessDecision(RequestModel):
    decision: Literal["approve", "deny"]
    expires_at: datetime | None = None


class AccessRequestItem(ResponseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    tenant_name: str
    requested_by: str
    reason: str
    status: Literal["pending", "approved", "denied", "expired"]
    expires_at: datetime | None
    created_at: datetime


SpendState = Literal["ok", "low_cost", "blocked"]


class DailySpend(ResponseModel):
    # Empty for people without a primary department, such as the first Admin
    department_id: uuid.UUID | None
    department_name: str | None
    user_email: str | None
    used_usd: float
    limit_usd: float
    state: SpendState


class ReindexState(BaseModel):
    status: Literal["running", "paused"]
    reason: str | None


class OrgSpend(ResponseModel):
    month_used_usd: float
    month_limit_usd: float
    state: SpendState
    reason: str | None
    platform_cap_reached: bool
    daily: list[DailySpend]
    reindex: ReindexState | None
