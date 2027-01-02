"""Spend limits: reserve the most a call can cost, then record what it did cost.

Every reservation runs in its own short transaction under one platform-wide lock, so
parallel requests cannot pass a limit together.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time
from decimal import ROUND_UP, Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import Select, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Account, Department, PlatformSetting, Tenant, TenantSetting, UsageLedger, User
from app.db.session import as_identity, system_session
from app.services.organisation import TenantSettings

SWITCH_AT = Decimal("0.80")
DEFAULT_PLATFORM_CAP = Decimal(25)
_LOCK_KEY = 7_305_401
_CENT = Decimal("0.000001")
# Azure charges fall outside the OpenAI caps, and Free mode costs nothing.
_CAPPED_PROVIDER = "openai"

REASONS = {
    "daily": "The daily AI spending limit of your department is reached. It resets at midnight.",
    "organisation": "The monthly AI spending cap of your organisation is reached.",
    "platform": "The monthly AI spending cap of the whole platform is reached.",
}


class SpendLimitError(Exception):
    """A limit would be passed. scope is daily, organisation or platform."""

    def __init__(self, scope: str):
        super().__init__(REASONS[scope])
        self.scope = scope


@dataclass(frozen=True)
class Option:
    """One model that could serve the call, with the most it can cost."""

    model: str
    cost: Decimal


@dataclass(frozen=True)
class Reservation:
    id: uuid.UUID
    tenant_id: uuid.UUID
    option: Option


@dataclass(frozen=True)
class Limit:
    scope: str
    used: Decimal
    limit: Decimal


def _money(value: float | Decimal) -> Decimal:
    return Decimal(str(value))


def _zone(name: str | None) -> ZoneInfo:
    return ZoneInfo(name or "UTC")


def day_start(timezone: str | None, now: datetime | None = None) -> datetime:
    local = (now or datetime.now(UTC)).astimezone(_zone(timezone))
    return datetime.combine(local.date(), time.min, tzinfo=local.tzinfo).astimezone(UTC)


def month_start(timezone: str | None, now: datetime | None = None) -> datetime:
    local = (now or datetime.now(UTC)).astimezone(_zone(timezone))
    return datetime.combine(local.date().replace(day=1), time.min, tzinfo=local.tzinfo).astimezone(UTC)


def _used(tenant_id: uuid.UUID, since: datetime) -> Select:
    return select(func.coalesce(func.sum(UsageLedger.cost), 0)).where(
        UsageLedger.tenant_id == tenant_id,
        UsageLedger.provider == _CAPPED_PROVIDER,
        UsageLedger.created_at >= since,
    )


async def _platform_limit(db: AsyncSession) -> Limit:
    cap = await db.scalar(select(PlatformSetting.monthly_cap_usd).limit(1))
    used = await db.scalar(text("SELECT platform_spend_since(:since)"), {"since": month_start("UTC")})
    return Limit("platform", Decimal(used or 0), DEFAULT_PLATFORM_CAP if cap is None else cap)


async def _limits(
    db: AsyncSession,
    settings: TenantSettings,
    tenant_id: uuid.UUID,
    department_id: uuid.UUID | None,
    user_id: uuid.UUID | None,
    daily: bool,
) -> list[Limit]:
    limits = []
    if daily:
        query = _used(tenant_id, day_start(settings.timezone)).where(
            UsageLedger.purpose != "reindex", UsageLedger.department_id.is_not_distinct_from(department_id)
        )
        if settings.spend_mode == "department_user":
            query = query.where(UsageLedger.user_id.is_not_distinct_from(user_id))
        limits.append(Limit("daily", await db.scalar(query), _money(settings.daily_limit_usd)))
    month = await db.scalar(_used(tenant_id, month_start(settings.timezone)))
    limits.append(Limit("organisation", month, _money(settings.monthly_cap_usd)))
    limits.append(await _platform_limit(db))
    return limits


def choose(options: Sequence[Option], limits: Sequence[Limit]) -> Option:
    """Pick the first option that fits. options are ordered by preference and end with the cheapest."""
    if any(limit.used >= limit.limit * SWITCH_AT for limit in limits):
        options = options[-1:]
    blocked = "organisation"
    for option in options:
        passed = [limit for limit in limits if limit.used + option.cost > limit.limit]
        if not passed:
            return option
        blocked = passed[0].scope
    raise SpendLimitError(blocked)


async def reserve(
    *,
    tenant_id: uuid.UUID,
    settings: TenantSettings,
    provider: str,
    options: Sequence[Option],
    purpose: str,
    department_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> Reservation:
    async with system_session(tenant_id) as db:
        option = options[0]
        if provider == _CAPPED_PROVIDER:
            await db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _LOCK_KEY})
            daily = purpose != "reindex"
            option = choose(options, await _limits(db, settings, tenant_id, department_id, user_id, daily))
        entry = UsageLedger(
            tenant_id=tenant_id,
            department_id=None if purpose == "reindex" else department_id,
            user_id=None if purpose == "reindex" else user_id,
            purpose=purpose,
            provider=provider,
            model=option.model,
            input_tokens=0,
            output_tokens=0,
            cost=option.cost.quantize(_CENT, ROUND_UP),
            status="reserved",
        )
        db.add(entry)
        await db.flush()
        reservation = Reservation(entry.id, tenant_id, option)
        await db.commit()
    return reservation


async def settle(
    reservation: Reservation, cost: Decimal, input_tokens: int = 0, output_tokens: int = 0
) -> None:
    async with system_session(reservation.tenant_id) as db:
        entry = await db.get(UsageLedger, reservation.id)
        if entry is not None:
            entry.cost = cost.quantize(_CENT, ROUND_UP)
            entry.input_tokens = input_tokens
            entry.output_tokens = output_tokens
            entry.status = "settled"
        await db.commit()


def _state(used: Decimal, limit: Decimal) -> str:
    if used >= limit:
        return "blocked"
    return "low_cost" if used >= limit * SWITCH_AT else "ok"


async def get_spend_summary(db: AsyncSession, tenant_id: uuid.UUID | None = None) -> dict:
    """Current use against each limit.

    Pass the organisation's session with tenant_id. Without tenant_id it covers the whole platform
    and needs identity_session.
    """
    platform = await _platform_limit(db)
    if tenant_id is None:
        rows = []
        query = select(Tenant.id, Tenant.name, TenantSetting.timezone, TenantSetting.monthly_cap_usd).join(
            TenantSetting, TenantSetting.tenant_id == Tenant.id
        )
        for row_id, name, timezone, cap in (await db.execute(query.order_by(Tenant.name))).all():
            used = await db.scalar(_used(row_id, month_start(timezone)))
            rows.append({"id": str(row_id), "name": name, "used_usd": float(used), "limit_usd": float(cap)})
        return {"cap_usd": float(platform.limit), "used_usd": float(platform.used), "organisations": rows}

    settings = await db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id))
    used = await db.scalar(_used(tenant_id, month_start(settings.timezone)))
    reached = platform.used >= platform.limit
    states = [_state(used, settings.monthly_cap_usd), _state(platform.used, platform.limit)]
    state = next((s for s in ("blocked", "low_cost") if s in states), "ok")
    reason = None
    if state != "ok":
        scope = "platform" if states[0] != state else "organisation"
        reason = (
            REASONS[scope]
            if state == "blocked"
            else f"80 percent of the {scope} cap is used, so the low-cost model is on."
        )
    return {
        "month_used_usd": float(used),
        "month_limit_usd": float(settings.monthly_cap_usd),
        "state": state,
        "reason": reason,
        "platform_cap_reached": reached,
        "daily": await _daily_rows(db, tenant_id, settings),
        "reindex": {"status": settings.reindex_status, "reason": settings.reindex_message}
        if settings.reindex_status in ("running", "paused")
        else None,
    }


async def _daily_rows(db: AsyncSession, tenant_id: uuid.UUID, settings: TenantSetting) -> list[dict]:
    limit = settings.daily_limit_usd
    per_user = settings.spend_mode == "department_user"
    spend = (
        select(
            UsageLedger.department_id,
            (UsageLedger.user_id if per_user else func.cast(None, UsageLedger.user_id.type)).label("user_id"),
            func.sum(UsageLedger.cost).label("used"),
        )
        .where(
            UsageLedger.tenant_id == tenant_id,
            UsageLedger.provider == _CAPPED_PROVIDER,
            UsageLedger.purpose != "reindex",
            UsageLedger.created_at >= day_start(settings.timezone),
        )
        .group_by(UsageLedger.department_id, *([UsageLedger.user_id] if per_user else []))
    )
    used = {(row.department_id, row.user_id): row.used for row in (await db.execute(spend)).all()}
    departments = (
        await db.execute(
            select(Department.id, Department.name)
            .where(Department.tenant_id == tenant_id)
            .order_by(Department.name)
        )
    ).all()
    emails: dict[uuid.UUID, str] = {}
    if per_user:
        ids = [user_id for _, user_id in used if user_id]
        query = select(User.id, Account.email).join(Account, Account.id == User.account_id)
        async with as_identity(db):
            found = await db.execute(query.where(User.tenant_id == tenant_id, User.id.in_(ids)))
            emails = dict(found.all())
    rows = []
    # People without a primary department, such as the first Admin, share a limit of their own.
    without = [(None, None)] if any(key[0] is None for key in used) else []
    for department_id, name in [*departments, *without]:
        keys = [key for key in used if key[0] == department_id] or (
            [] if per_user else [(department_id, None)]
        )
        for key in keys:
            amount = used.get(key, Decimal(0))
            rows.append(
                {
                    "department_id": str(department_id) if department_id else None,
                    "department_name": name,
                    "user_email": emails.get(key[1]) if key[1] else None,
                    "used_usd": float(amount),
                    "limit_usd": float(limit),
                    "state": _state(amount, limit),
                }
            )
    return rows
