"""All tables (design sections 5 and 23). Row-level security rules live in the migrations."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

Uuid = UUID(as_uuid=True)
Time = DateTime(timezone=True)
Money = Numeric(12, 6)


def utcnow() -> datetime:
    return datetime.now(UTC)


def one_of(column: str, *values: str) -> CheckConstraint:
    allowed = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=f"{column}_allowed")


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class IdMixin:
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(Time, default=utcnow, server_default=text("now()"))


class UpdatedMixin:
    updated_at: Mapped[datetime] = mapped_column(
        Time, default=utcnow, onupdate=utcnow, server_default=text("now()")
    )


def tenant_fk(**kwargs: Any) -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, ForeignKey("tenants.id"), index=True, **kwargs)


# ---------------------------------------------------------------- organisations


class Tenant(IdMixin, UpdatedMixin, Base):
    __tablename__ = "tenants"
    __table_args__ = (
        one_of("status", "setup", "active", "suspended", "offboarded"),
        one_of("offboarding_choice", "export_then_delete", "delete_now", "keep_until"),
        CheckConstraint(
            "offboarding_choice <> 'keep_until' OR keep_until IS NOT NULL", name="keep_until_has_date"
        ),
    )
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="setup", server_default="setup")
    contract_terms: Mapped[str] = mapped_column(Text, default="", server_default="")
    offboarding_choice: Mapped[str | None] = mapped_column(String(30))
    keep_until: Mapped[date | None] = mapped_column(Date)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    decided_at: Mapped[datetime | None] = mapped_column(Time)
    export_key: Mapped[str | None] = mapped_column(Text)


class TenantSetting(UpdatedMixin, Base):
    """One row per organisation. Defaults are those of design section 25."""

    __tablename__ = "tenant_settings"
    __table_args__ = (
        one_of("ai_mode", "free", "paid"),
        one_of("free_provider", "gemini", "lm_studio"),
        one_of("ocr_provider", "tesseract", "azure", "openai"),
        one_of("mfa_policy", "off", "admins", "everyone"),
        one_of("spend_mode", "department", "department_user"),
        one_of("default_language", "en", "hi", "ta"),
        one_of("reindex_status", "idle", "running", "paused"),
        CheckConstraint("NOT (ocr_provider = 'openai' AND redact_before_openai)", name="no_ocr_leak"),
        CheckConstraint("daily_limit_usd >= 0 AND monthly_cap_usd >= 0", name="limits_positive"),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(Time, default=utcnow, server_default=text("now()"))
    ai_mode: Mapped[str | None] = mapped_column(String(10))
    free_provider: Mapped[str] = mapped_column(String(20), default="gemini")
    gemini_warning_accepted_at: Mapped[datetime | None] = mapped_column(Time)
    gemini_warning_accepted_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    ocr_provider: Mapped[str] = mapped_column(String(20), default="tesseract")
    safety_check: Mapped[bool] = mapped_column(Boolean, default=False)
    malware_scan: Mapped[bool] = mapped_column(Boolean, default=False)
    chat_history: Mapped[bool] = mapped_column(Boolean, default=False)
    google_login: Mapped[bool] = mapped_column(Boolean, default=False)
    citations: Mapped[bool] = mapped_column(Boolean, default=True)
    mfa_policy: Mapped[str] = mapped_column(String(10), default="admins")
    redaction: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=lambda: ["email", "national_id", "phone", "bank"]
    )
    redact_before_openai: Mapped[bool] = mapped_column(Boolean, default=True)
    log_retention_days: Mapped[int] = mapped_column(Integer, default=365)
    chat_retention_days: Mapped[int] = mapped_column(Integer, default=365)
    role_access_levels: Mapped[dict[str, int]] = mapped_column(
        JSONB, default=lambda: {"viewer": 1, "analyst": 2, "admin": 3}
    )
    chat_rate_per_minute: Mapped[int] = mapped_column(Integer, default=10)
    lockout_attempts: Mapped[int] = mapped_column(Integer, default=5)
    lockout_minutes: Mapped[int] = mapped_column(Integer, default=15)
    spend_mode: Mapped[str] = mapped_column(String(20), default="department")
    daily_limit_usd: Mapped[Decimal] = mapped_column(Money, default=Decimal(1))
    monthly_cap_usd: Mapped[Decimal] = mapped_column(Money, default=Decimal(5))
    incident_roles: Mapped[list[str]] = mapped_column(ARRAY(Text), default=lambda: ["analyst", "admin"])
    security_emails: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    timezone: Mapped[str | None] = mapped_column(String(64))
    languages: Mapped[list[str]] = mapped_column(ARRAY(Text), default=lambda: ["en"])
    default_language: Mapped[str] = mapped_column(String(2), default="en")
    reindex_status: Mapped[str] = mapped_column(String(10), default="idle", server_default="idle")
    reindex_message: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------- platform


class PlatformAdmin(IdMixin, UpdatedMixin, Base):
    __tablename__ = "platform_admins"
    email: Mapped[str] = mapped_column(String(320), unique=True)
    hashed_password: Mapped[str] = mapped_column(Text)
    mfa_secret: Mapped[str | None] = mapped_column(Text)
    mfa_last_step: Mapped[int | None] = mapped_column(BigInteger)
    recovery_code_hashes: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(Time)


class PlatformAuditLog(IdMixin, Base):
    """Holds no organisation content and is kept after the organisation's data is deleted."""

    __tablename__ = "platform_audit_logs"
    platform_admin_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    platform_admin_email: Mapped[str | None] = mapped_column(String(320))
    action: Mapped[str] = mapped_column(String(60), index=True)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    tenant_name: Mapped[str | None] = mapped_column(String(200))
    choice: Mapped[str | None] = mapped_column(String(30))
    reason: Mapped[str | None] = mapped_column(Text)


class PlatformSetting(UpdatedMixin, Base):
    """A single row with the platform-wide monthly OpenAI cap."""

    __tablename__ = "platform_settings"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    monthly_cap_usd: Mapped[Decimal] = mapped_column(Money, default=Decimal(25), server_default="25")


# ---------------------------------------------------------------- people and sign-in


class Account(IdMixin, UpdatedMixin, Base):
    """One per person, shared by every organisation that person belongs to."""

    __tablename__ = "accounts"
    __table_args__ = (
        one_of("status", "active", "locked"),
        CheckConstraint("email = lower(email)", name="email_lower"),
    )
    email: Mapped[str] = mapped_column(String(320), unique=True)
    hashed_password: Mapped[str | None] = mapped_column(Text)
    mfa_secret: Mapped[str | None] = mapped_column(Text)
    mfa_last_step: Mapped[int | None] = mapped_column(BigInteger)
    recovery_code_hashes: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(Time)
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10), default="active")


class User(IdMixin, UpdatedMixin, Base):
    """A person's membership of one organisation."""

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("tenant_id", "account_id"),
        one_of("role", "viewer", "analyst", "admin"),
        one_of("status", "invited", "active", "disabled"),
    )
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    account_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("accounts.id"), index=True)
    role: Mapped[str] = mapped_column(String(10))
    all_departments: Mapped[bool] = mapped_column(Boolean, default=False)
    primary_department_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("departments.id"))
    language: Mapped[str] = mapped_column(String(2), default="en")
    status: Mapped[str] = mapped_column(String(10), default="invited")


class Department(IdMixin, UpdatedMixin, Base):
    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    name: Mapped[str] = mapped_column(String(100))


class Category(IdMixin, UpdatedMixin, Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name"),
        one_of("playbook", "hr_policy", "it_policy", "finops_ops", "security_incident", "general_policy"),
    )
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    name: Mapped[str] = mapped_column(String(100))
    playbook: Mapped[str] = mapped_column(String(30), default="general_policy")


class UserDepartment(IdMixin, Base):
    __tablename__ = "user_departments"
    __table_args__ = (UniqueConstraint("user_id", "department_id"),)
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))
    department_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("departments.id"), index=True)
    granted_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    granted_at: Mapped[datetime] = mapped_column(Time, default=utcnow)


class Invite(IdMixin, Base):
    __tablename__ = "invites"
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(Time)
    used_at: Mapped[datetime | None] = mapped_column(Time)


class ResetToken(IdMixin, Base):
    __tablename__ = "reset_tokens"
    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(Time)
    used_at: Mapped[datetime | None] = mapped_column(Time)


class AuthSession(IdMixin, Base):
    """A signed-in browser. Exactly one of account_id and platform_admin_id is set."""

    __tablename__ = "auth_sessions"
    __table_args__ = (
        CheckConstraint("(account_id IS NULL) <> (platform_admin_id IS NULL)", name="one_owner"),
    )
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    platform_admin_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("platform_admins.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    previous_token_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    rotated_at: Mapped[datetime | None] = mapped_column(Time)
    expires_at: Mapped[datetime] = mapped_column(Time)
    absolute_expires_at: Mapped[datetime] = mapped_column(Time)
    revoked_at: Mapped[datetime | None] = mapped_column(Time)


class LoginChallenge(IdMixin, Base):
    """The step between proving identity and being signed in: organisation choice or MFA."""

    __tablename__ = "login_challenges"
    __table_args__ = (one_of("purpose", "choose_organisation", "mfa", "mfa_setup"),)
    account_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("accounts.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))
    platform_admin_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("platform_admins.id", ondelete="CASCADE")
    )
    purpose: Mapped[str] = mapped_column(String(30))
    method: Mapped[str] = mapped_column(String(10), default="password")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    pending_secret: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(Time)
    used_at: Mapped[datetime | None] = mapped_column(Time)


class ApprovedContact(IdMixin, Base):
    __tablename__ = "approved_contacts"
    __table_args__ = (UniqueConstraint("tenant_id", "type", "value"), one_of("type", "email", "phone"))
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    type: Mapped[str] = mapped_column(String(10))
    value: Mapped[str] = mapped_column(String(320))
    label: Mapped[str] = mapped_column(String(200), default="")
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)


# ---------------------------------------------------------------- documents


class PolicyDocument(IdMixin, UpdatedMixin, Base):
    __tablename__ = "policy_documents"
    __table_args__ = (
        UniqueConstraint("document_group_id", "version"),
        Index("uq_policy_documents_current", "document_group_id", unique=True, postgresql_where="is_current"),
        one_of("status", "queued", "held", "processing", "ready", "failed", "archived"),
        one_of("scan_status", "pending", "clean", "infected", "failed", "not_scanned"),
        one_of("storage_location", "blob", "local", "both"),
        CheckConstraint("access_level BETWEEN 1 AND 3", name="access_level_range"),
    )
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    document_group_id: Mapped[uuid.UUID] = mapped_column(Uuid, default=uuid.uuid4)
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    title: Mapped[str] = mapped_column(String(255))
    filename: Mapped[str] = mapped_column(String(255), default="")
    content_type: Mapped[str] = mapped_column(String(120), default="")
    category_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("categories.id"), index=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("departments.id"), index=True)
    access_level: Mapped[int] = mapped_column(SmallInteger)
    file_sha256: Mapped[str] = mapped_column(String(64))
    storage_location: Mapped[str] = mapped_column(String(10), default="local")
    storage_path: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="queued")
    status_reason: Mapped[str | None] = mapped_column(Text)
    scan_status: Mapped[str] = mapped_column(String(20), default="pending")
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)


class DocumentChunk(IdMixin, Base):
    """During a re-index two rows exist per chunk_index, so that pair is deliberately not unique."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        Index("ix_document_chunks_document", "document_id", "chunk_index"),
        CheckConstraint("access_level BETWEEN 1 AND 3", name="access_level_range"),
    )
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("policy_documents.id", ondelete="CASCADE")
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("departments.id"))
    access_level: Mapped[int] = mapped_column(SmallInteger)
    chunk_index: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    embedding_1536: Mapped[Any | None] = mapped_column(Vector(1536))
    embedding_768: Mapped[Any | None] = mapped_column(Vector(768))
    embedding_provider: Mapped[str | None] = mapped_column(String(20))
    embedding_model: Mapped[str | None] = mapped_column(String(100))
    vector_size: Mapped[int | None] = mapped_column(Integer)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)


class CloudCost(IdMixin, Base):
    __tablename__ = "cloud_costs"
    __table_args__ = (
        Index("ix_cloud_costs_tenant_date", "tenant_id", "date"),
        one_of("source", "sample", "live"),
    )
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    department_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("departments.id"))
    service: Mapped[str] = mapped_column(String(100))
    resource_group: Mapped[str] = mapped_column(String(100))
    date: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    source: Mapped[str] = mapped_column(String(10), default="sample")


# ---------------------------------------------------------------- incidents, audit, chat


class SecurityIncident(IdMixin, UpdatedMixin, Base):
    __tablename__ = "security_incidents"
    __table_args__ = (
        one_of("severity", "LOW", "MEDIUM", "HIGH"),
        one_of("status", "draft", "open", "acknowledged", "closed"),
        one_of("email_status", "queued", "sent", "failed"),
    )
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    department_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("departments.id"))
    reporter_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    summary: Mapped[str] = mapped_column(String(2000))
    severity: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default="draft")
    draft_expires_at: Mapped[datetime | None] = mapped_column(Time)
    confirmed_at: Mapped[datetime | None] = mapped_column(Time)
    email_status: Mapped[str | None] = mapped_column(String(10))


class SecurityAuditLog(IdMixin, Base):
    """Append only. proof_hash chains to previous_hash, so a changed or missing row is detectable."""

    __tablename__ = "security_audit_logs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "seq"),
        Index("ix_security_audit_logs_tenant_time", "tenant_id", "created_at"),
        Index("ix_security_audit_logs_departments", "department_ids", postgresql_using="gin"),
        one_of("severity", "LOW", "MEDIUM", "HIGH"),
    )
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    seq: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    department_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(Uuid), default=list)
    event_type: Mapped[str] = mapped_column(String(60), index=True)
    severity: Mapped[str] = mapped_column(String(10))
    playbook_used: Mapped[str | None] = mapped_column(String(50))
    model_routed: Mapped[str | None] = mapped_column(String(100))
    tools_invoked: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))
    execution_hash: Mapped[str | None] = mapped_column(String(64))
    proof_hash: Mapped[str] = mapped_column(String(64))
    previous_hash: Mapped[str] = mapped_column(String(64))
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))


class AuditChainHead(UpdatedMixin, Base):
    """The newest hash of each organisation. Its row lock allows one audit writer at a time."""

    __tablename__ = "audit_chain_heads"
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"), primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, default=0)
    last_hash: Mapped[str] = mapped_column(String(64))
    signature: Mapped[str] = mapped_column(String(64))


class AuditCheckpoint(IdMixin, Base):
    """Where the chain starts after retention removed the older entries."""

    __tablename__ = "audit_checkpoints"
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    last_seq: Mapped[int] = mapped_column(BigInteger)
    last_hash: Mapped[str] = mapped_column(String(64))
    removed_count: Mapped[int] = mapped_column(Integer)
    signature: Mapped[str] = mapped_column(String(64))


class Conversation(IdMixin, UpdatedMixin, Base):
    __tablename__ = "conversations"
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    language: Mapped[str] = mapped_column(String(2), default="en")


class Message(IdMixin, Base):
    __tablename__ = "messages"
    __table_args__ = (one_of("role", "user", "assistant"),)
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(2), default="en")
    citations: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))


# ---------------------------------------------------------------- spend, requests, queue


class UsageLedger(IdMixin, UpdatedMixin, Base):
    """tenant_id becomes empty when an organisation is deleted, so the platform total stays correct."""

    __tablename__ = "usage_ledger"
    __table_args__ = (
        Index("ix_usage_ledger_tenant_time", "tenant_id", "created_at"),
        Index("ix_usage_ledger_time", "created_at"),
        one_of("purpose", "chat", "question", "ingestion", "reindex", "ocr", "safety"),
        one_of("status", "reserved", "settled"),
    )
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("tenants.id"))
    department_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    purpose: Mapped[str] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(100))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    status: Mapped[str] = mapped_column(String(10), default="reserved")


class AccessRequest(IdMixin, UpdatedMixin, Base):
    __tablename__ = "access_requests"
    __table_args__ = (one_of("status", "pending", "approved", "denied"),)
    tenant_id: Mapped[uuid.UUID] = tenant_fk()
    platform_admin_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    platform_admin_email: Mapped[str] = mapped_column(String(320))
    reason: Mapped[str] = mapped_column(Text)
    approver_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    expires_at: Mapped[datetime | None] = mapped_column(Time)


class Job(IdMixin, UpdatedMixin, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_ready", "run_after", postgresql_where="status = 'queued'"),
        Index("uq_jobs_dedupe", "dedupe_key", unique=True, postgresql_where="dedupe_key IS NOT NULL"),
        one_of("status", "queued", "running", "done", "failed"),
    )
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("tenants.id"), index=True)
    type: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(10), default="queued")
    attempts: Mapped[int] = mapped_column(SmallInteger, default=0)
    run_after: Mapped[datetime] = mapped_column(Time, default=utcnow)
    locked_at: Mapped[datetime | None] = mapped_column(Time)
    last_error: Mapped[str | None] = mapped_column(Text)
    dedupe_key: Mapped[str | None] = mapped_column(String(200))


class RateEvent(Base):
    """Timestamps for the sliding window. The key is a hash and never contains an email or address."""

    __tablename__ = "rate_events"
    __table_args__ = (Index("ix_rate_events_key_time", "key", "created_at"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(Time, default=utcnow, server_default=text("now()"))
