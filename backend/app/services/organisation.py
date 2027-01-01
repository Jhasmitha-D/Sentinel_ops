"""An organisation's settings, departments, categories and approved work contacts."""

import re
import uuid
from typing import Any, Literal, NamedTuple
from zoneinfo import available_timezones

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import AuthContext
from app.db.models import ApprovedContact, Category, Department, Tenant, TenantSetting, utcnow
from app.guardrails.output_guard import OutputPolicy
from app.services.audit_proof import record_security_event
from app.services.errors import Conflict, Forbidden, Invalid, NotFound
from app.worker.queue import enqueue_job

Role = Literal["viewer", "analyst", "admin"]
Language = Literal["en", "hi", "ta"]
RedactionType = Literal["email", "national_id", "phone", "bank"]


class TenantSettings(BaseModel):
    """Every setting of design section 25, typed."""

    model_config = ConfigDict(frozen=True, from_attributes=True)

    ai_mode: Literal["free", "paid"] | None
    free_provider: Literal["gemini", "lm_studio"]
    ocr_provider: Literal["tesseract", "azure", "openai"]
    safety_check: bool
    malware_scan: bool
    chat_history: bool
    google_login: bool
    citations: bool
    mfa_policy: Literal["off", "admins", "everyone"]
    redaction: list[RedactionType]
    redact_before_openai: bool
    log_retention_days: int
    chat_retention_days: int
    role_access_levels: dict[Role, int]
    chat_rate_per_minute: int
    lockout_attempts: int
    lockout_minutes: int
    spend_mode: Literal["department", "department_user"]
    daily_limit_usd: float
    monthly_cap_usd: float
    incident_roles: list[Role]
    security_emails: list[str]
    timezone: str | None
    languages: list[Language]
    default_language: Language

    @property
    def missing(self) -> list[str]:
        return [name for name in ("ai_mode", "timezone", "security_emails") if not getattr(self, name)]

    @property
    def ready(self) -> bool:
        """AI features and indexing stay off until AI mode, time zone and security email are set."""
        return not self.missing

    @property
    def provider(self) -> Literal["openai", "gemini", "lm_studio"] | None:
        """The AI provider of the chosen mode."""
        if self.ai_mode is None:
            return None
        return "openai" if self.ai_mode == "paid" else self.free_provider


class ContactPair(NamedTuple):
    type: str
    value: str


async def load_tenant_settings(db: AsyncSession, tenant_id: uuid.UUID) -> TenantSettings:
    row = await db.get(TenantSetting, tenant_id, populate_existing=True)
    if row is None:
        raise NotFound("Organisation not found.")
    return TenantSettings.model_validate(row)


async def list_approved_contacts(db: AsyncSession, tenant_id: uuid.UUID) -> list[ContactPair]:
    rows = await db.execute(
        select(ApprovedContact.type, ApprovedContact.value).where(ApprovedContact.tenant_id == tenant_id)
    )
    return [ContactPair(*row) for row in rows]


# ---------------------------------------------------------------- settings


def settings_view(settings: TenantSettings) -> dict[str, Any]:
    return settings.model_dump() | {
        "ai_ready": settings.ready,
        "missing_setup": settings.missing,
        "lm_studio_available": get_settings().lm_studio_available,
    }


def _check_settings(new: TenantSettings) -> None:
    if new.default_language not in new.languages:
        raise Invalid("The default language must be one of the allowed languages.")
    if set(new.role_access_levels) != {"viewer", "analyst", "admin"}:
        raise Invalid("Set an access level for viewer, analyst and admin.")
    if new.timezone is not None and new.timezone not in available_timezones():
        raise Invalid("Choose a valid time zone, for example Asia/Kolkata.")
    if new.ocr_provider == "openai" and new.redact_before_openai:
        raise Invalid("OpenAI OCR cannot be used while redaction before OpenAI is on.")
    if new.ai_mode == "free" and new.ocr_provider != "tesseract":
        raise Invalid("Free mode supports Tesseract OCR only.")
    if new.free_provider == "lm_studio" and not get_settings().lm_studio_available:
        raise Invalid("LM Studio is not available.")


async def update_settings(
    db: AsyncSession,
    auth: AuthContext,
    changes: dict[str, Any],
    *,
    confirm_ai_mode: bool = False,
    accept_gemini_warning: bool = False,
    scan_existing_files: bool | None = None,
) -> TenantSettings:
    row = await db.get(TenantSetting, auth.tenant_id, with_for_update=True, populate_existing=True)
    if row is None:
        raise NotFound("Organisation not found.")
    old = TenantSettings.model_validate(row)
    new = TenantSettings.model_validate(old.model_dump() | changes)
    changed = {name for name in changes if getattr(old, name) != getattr(new, name)}
    _check_settings(new)

    if new.provider != old.provider:
        if not confirm_ai_mode:
            raise Invalid("Confirm the change of AI mode.")
        if new.provider == "gemini":
            if not accept_gemini_warning:
                raise Invalid(
                    "Accept the Gemini warning: Google may use prompts and answers, and people may review them."
                )
            row.gemini_warning_accepted_at = utcnow()
            row.gemini_warning_accepted_by = auth.user_id
    turned_on_scan = "malware_scan" in changed and new.malware_scan
    if turned_on_scan and scan_existing_files is None:
        raise Invalid("Choose whether to scan existing files.")

    for name in changed:
        setattr(row, name, changes[name])
    if changed:
        await record_security_event(
            db=db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            event_type="SETTINGS_CHANGED",
            severity="MEDIUM",
            details={
                "changes": {n: {"from": getattr(old, n), "to": getattr(new, n)} for n in sorted(changed)},
                "scan_existing_files": scan_existing_files if turned_on_scan else None,
            },
            department_ids=[],
        )
    if old.provider is not None and new.provider != old.provider:
        await enqueue_job(db, auth.tenant_id, "reindex", {"tenant_id": str(auth.tenant_id)})
    if turned_on_scan and scan_existing_files:
        await enqueue_job(db, auth.tenant_id, "rescan", {"tenant_id": str(auth.tenant_id)})
    if new.ready:
        tenant = await db.get(Tenant, auth.tenant_id)
        if tenant and tenant.status == "setup":
            tenant.status = "active"
    await db.commit()
    return new


# ---------------------------------------------------------------- departments and categories


async def _save(db: AsyncSession, message: str) -> None:
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise Conflict(message) from None


async def _log_change(db: AsyncSession, auth: AuthContext, event: str, **details: Any) -> None:
    await record_security_event(
        db=db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        event_type=event,
        details=details,
        department_ids=[],
    )
    await db.commit()


async def list_departments(db: AsyncSession, auth: AuthContext) -> list[Department]:
    query = select(Department).where(Department.tenant_id == auth.tenant_id).order_by(Department.name)
    if not auth.all_departments:
        query = query.where(Department.id.in_(auth.departments))
    return list(await db.scalars(query))


async def create_department(db: AsyncSession, auth: AuthContext, name: str) -> Department:
    department = Department(tenant_id=auth.tenant_id, name=name)
    db.add(department)
    await _save(db, "A department with this name already exists.")
    await _log_change(db, auth, "DEPARTMENT_CREATED", department_id=department.id, name=name)
    return department


async def rename_department(
    db: AsyncSession, auth: AuthContext, department_id: uuid.UUID, name: str
) -> Department:
    department = await _get(db, Department, auth, department_id)
    old, department.name = department.name, name
    await _save(db, "A department with this name already exists.")
    await _log_change(db, auth, "DEPARTMENT_RENAMED", department_id=department_id, old=old, new=name)
    return department


async def delete_department(db: AsyncSession, auth: AuthContext, department_id: uuid.UUID) -> None:
    department = await _get(db, Department, auth, department_id)
    await db.delete(department)
    await _save(db, "This department is in use. Move its people, documents and records first.")
    await _log_change(db, auth, "DEPARTMENT_DELETED", department_id=department_id, name=department.name)


async def _get(db: AsyncSession, model: type, auth: AuthContext, item_id: uuid.UUID) -> Any:
    item = await db.scalar(select(model).where(model.id == item_id, model.tenant_id == auth.tenant_id))
    if item is None:
        raise NotFound("Not found.")
    return item


async def list_categories(db: AsyncSession, auth: AuthContext) -> list[Category]:
    return list(
        await db.scalars(select(Category).where(Category.tenant_id == auth.tenant_id).order_by(Category.name))
    )


async def create_category(db: AsyncSession, auth: AuthContext, name: str, playbook: str) -> Category:
    category = Category(tenant_id=auth.tenant_id, name=name, playbook=playbook)
    db.add(category)
    await _save(db, "A category with this name already exists.")
    await _log_change(db, auth, "CATEGORY_CREATED", category_id=category.id, name=name, playbook=playbook)
    return category


async def update_category(
    db: AsyncSession, auth: AuthContext, category_id: uuid.UUID, name: str | None, playbook: str | None
) -> Category:
    category = await _get(db, Category, auth, category_id)
    category.name = name or category.name
    category.playbook = playbook or category.playbook
    await _save(db, "A category with this name already exists.")
    await _log_change(
        db, auth, "CATEGORY_CHANGED", category_id=category_id, name=category.name, playbook=category.playbook
    )
    return category


async def delete_category(db: AsyncSession, auth: AuthContext, category_id: uuid.UUID) -> None:
    category = await _get(db, Category, auth, category_id)
    await db.delete(category)
    await _save(db, "This category still has documents.")
    await _log_change(db, auth, "CATEGORY_DELETED", category_id=category_id, name=category.name)


# ---------------------------------------------------------------- approved work contacts


def _normal_contact(kind: str, value: str) -> str:
    if kind == "email":
        try:
            return validate_email(value, check_deliverability=False).normalized.lower()
        except EmailNotValidError:
            raise Invalid("Enter a valid email address.") from None
    digits = re.sub(r"[\s().-]", "", value)
    if not re.fullmatch(r"\+?\d{5,15}", digits):
        raise Invalid("Enter a valid phone number.")
    return digits


async def list_contacts(db: AsyncSession, auth: AuthContext) -> list[ApprovedContact]:
    return list(
        await db.scalars(
            select(ApprovedContact)
            .where(ApprovedContact.tenant_id == auth.tenant_id)
            .order_by(ApprovedContact.type, ApprovedContact.value)
        )
    )


async def add_contact(
    db: AsyncSession, auth: AuthContext, kind: str, value: str, label: str
) -> ApprovedContact:
    contact = ApprovedContact(
        tenant_id=auth.tenant_id,
        type=kind,
        value=_normal_contact(kind, value),
        label=label,
        approved_by=auth.user_id,
    )
    db.add(contact)
    await _save(db, "This contact is already approved.")
    await _log_change(db, auth, "APPROVED_CONTACT_ADDED", contact_id=contact.id, type=kind, label=label)
    return contact


async def remove_contact(db: AsyncSession, auth: AuthContext, contact_id: uuid.UUID) -> None:
    contact = await _get(db, ApprovedContact, auth, contact_id)
    await db.delete(contact)
    await _log_change(
        db, auth, "APPROVED_CONTACT_REMOVED", contact_id=contact_id, type=contact.type, label=contact.label
    )


def require_ai_ready(settings: TenantSettings) -> None:
    if not settings.ready:
        raise Forbidden("AI is off until an Admin sets the AI mode, time zone and security email.")


async def load_output_policy(db: AsyncSession, tenant_id: uuid.UUID) -> OutputPolicy:
    """What the output guard redacts for this organisation, and the work contacts it keeps."""
    settings = await load_tenant_settings(db, tenant_id)
    contacts = await list_approved_contacts(db, tenant_id)
    return OutputPolicy(
        redaction_types=frozenset(settings.redaction),
        approved_contacts=frozenset(contact.value for contact in contacts),
    )


async def spend(db: AsyncSession, auth: AuthContext) -> Any:
    from app.services.spend import get_spend_summary

    return await get_spend_summary(db, auth.tenant_id)
