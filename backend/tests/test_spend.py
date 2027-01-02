import asyncio
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import update

from app.core.model_gateway import AINotReadyError, ModelGateway, needs_strong_model
from app.core.providers.base import ChatResult, ProviderError, ProviderQuotaError
from app.db.models import PlatformSetting, UsageLedger
from app.db.session import identity_session, system_session
from app.services import spend
from app.services.spend import SpendLimitError
from tests.ai_fixtures import ledger, spent

LOW, STRONG = "gpt-6-luna", "gpt-6.2-sol"
COMPARE = "Compare storage and database cost in May and June"


async def chat(gateway, member, query="hi", playbook="hr_policy"):
    messages = [{"role": "system", "content": "S"}, {"role": "user", "content": query}]
    return await gateway.chat_completion(member.auth, messages, playbook=playbook, query=query)


@pytest.fixture
async def analyst(org):
    return await org.member("analyst", ("HR",))


@pytest.mark.parametrize(
    ("playbook", "query", "strong"),
    [
        ("hr_policy", "How many leave days do I get?", False),
        ("finops_ops", "What did storage cost in May?", False),
        ("finops_ops", COMPARE, True),
        ("finops_ops", "Show the cost trend by month", True),
        ("finops_ops", "मई और जून की लागत", True),
        ("finops_ops", "மே மற்றும் ஜூன் செலவு", True),
        ("security_incident", "I clicked a link", True),
        ("general_policy", "Compare the travel and expense policies", True),
        ("it_policy", "Can I install software?", False),
    ],
)
def test_routing_uses_the_playbook_and_the_question(playbook, query, strong):
    assert needs_strong_model(playbook, query) is strong
    assert ModelGateway().resolve_deployment("synthesis", playbook, query) == (STRONG if strong else LOW)


async def test_actual_use_replaces_the_reservation(org, gateway, ai, analyst):
    ai["openai"].script = [ChatResult("ok", [], 1000, 200)]
    response = await chat(gateway, analyst, COMPARE, "finops_ops")
    assert response.model_used == STRONG
    row = (await ledger(org))[0]
    assert (row.status, row.input_tokens, row.output_tokens) == ("settled", 1000, 200)
    assert row.cost == Decimal("0.004")
    assert row.department_id == org.departments["HR"].id
    assert row.user_id == analyst.auth.user_id


@pytest.mark.parametrize(
    ("used", "department", "model"),
    [("0.79", "HR", STRONG), ("0.80", "HR", LOW), ("3.99", None, STRONG), ("4.00", None, LOW)],
)
async def test_switch_at_80_percent(org, gateway, ai, analyst, used, department, model):
    await spent(org, used, department)
    assert (await chat(gateway, analyst, COMPARE, "finops_ops")).model_used == model


@pytest.mark.parametrize(
    ("used", "department", "scope"), [("0.999999", "HR", "daily"), ("4.999999", "IT", "organisation")]
)
async def test_block_before_a_limit_is_passed(org, gateway, ai, analyst, used, department, scope):
    await spent(org, used, department)
    with pytest.raises(SpendLimitError) as error:
        await chat(gateway, analyst)
    assert error.value.scope == scope
    assert ai["openai"].chats == []


async def test_platform_cap_blocks_everyone_and_an_organisation_cap_only_itself(make_org, gateway, ai):
    first, second = await make_org("One"), await make_org("Two")
    people = [await o.member("viewer", ("HR",)) for o in (first, second)]
    await spent(first, "5")
    with pytest.raises(SpendLimitError):
        await chat(gateway, people[0])
    assert (await chat(gateway, people[1])).model_used == LOW
    async with identity_session() as db:
        await db.execute(update(PlatformSetting).values(monthly_cap_usd=Decimal("5")))
        await db.commit()
    with pytest.raises(SpendLimitError) as error:
        await chat(gateway, people[1])
    assert error.value.scope == "platform"


async def test_limit_per_person_in_a_department(org, gateway, ai, analyst):
    await org.set(spend_mode="department_user")
    other = await org.member("viewer", ("HR",))
    await spent(org, "1", "HR", user_id=other.auth.user_id)
    assert (await chat(gateway, analyst)).model_used == LOW
    with pytest.raises(SpendLimitError):
        await chat(gateway, other)


async def test_parallel_requests_cannot_pass_a_limit_together(org, gateway, ai, analyst):
    await org.set(daily_limit_usd=Decimal("0.01"))
    results = await asyncio.gather(*(chat(gateway, analyst) for _ in range(15)), return_exceptions=True)
    done = [r for r in results if not isinstance(r, Exception)]
    assert all(isinstance(r, SpendLimitError) for r in results if isinstance(r, Exception))
    assert done
    async with system_session(org.id) as db:
        peak = await db.scalar(spend._used(org.id, spend.day_start("UTC")))
    assert peak <= Decimal("0.01")


async def test_reservations_count_while_calls_are_running(org, analyst, gateway):
    from app.services.organisation import load_tenant_settings

    async with system_session(org.id) as db:
        settings = await load_tenant_settings(db, org.id)
    values = {
        "tenant_id": org.id,
        "settings": settings,
        "provider": "openai",
        "options": [spend.Option(LOW, Decimal("0.3"))],
        "purpose": "question",
        "department_id": org.departments["HR"].id,
    }
    results = await asyncio.gather(*(spend.reserve(**values) for _ in range(10)), return_exceptions=True)
    assert sum(isinstance(r, spend.Reservation) for r in results) == 3


async def test_daily_limit_resets_at_the_organisations_midnight(org, gateway, ai, analyst):
    # 18:29 UTC is 23:59 in Kolkata and 18:31 UTC is 00:01 the next day.
    before, after = (datetime(2027, 1, 31, 18, minute, tzinfo=UTC) for minute in (29, 31))
    assert spend.day_start("Asia/Kolkata", before) == datetime(2027, 1, 30, 18, 30, tzinfo=UTC)
    assert spend.day_start("Asia/Kolkata", after) == datetime(2027, 1, 31, 18, 30, tzinfo=UTC)
    assert spend.month_start("Asia/Kolkata", before) == datetime(2026, 12, 31, 18, 30, tzinfo=UTC)
    assert spend.month_start("Asia/Kolkata", after) == datetime(2027, 1, 31, 18, 30, tzinfo=UTC)
    await org.set(monthly_cap_usd=Decimal(100))
    await spent(org, "1", "HR")
    with pytest.raises(SpendLimitError):
        await chat(gateway, analyst)
    from datetime import timedelta

    async with system_session(org.id) as db:
        yesterday = spend.day_start("Asia/Kolkata") - timedelta(seconds=1)
        await db.execute(update(UsageLedger).values(created_at=yesterday))
        await db.commit()
    assert (await chat(gateway, analyst)).model_used == LOW


async def test_reindexing_ignores_the_daily_limit_but_not_the_cap(org, gateway, ai):
    await org.set(daily_limit_usd=Decimal(0))
    await gateway.embed_text("text", org.id, "reindex")
    with pytest.raises(SpendLimitError):
        await gateway.embed_text("text", org.id, "question")
    row = (await ledger(org))[0]
    assert (row.purpose, row.department_id, row.user_id) == ("reindex", None, None)
    await spent(org, "5")
    with pytest.raises(SpendLimitError):
        await gateway.embed_text("text", org.id, "reindex")


async def test_azure_costs_are_recorded_outside_the_caps(org, gateway, ai, analyst):
    await spent(org, "50", provider="azure", purpose="ocr")
    assert (await chat(gateway, analyst)).model_used == LOW


async def test_failed_calls_are_charged_only_when_they_may_be_billed(org, gateway, ai, analyst):
    ai["openai"].script = [ProviderError("refused"), ProviderError("timeout", maybe_billed=True)]
    for _ in range(2):
        with pytest.raises(ProviderError):
            await chat(gateway, analyst)
    refused, unclear = await ledger(org)
    assert refused.cost == 0
    assert unclear.cost > 0
    assert {refused.status, unclear.status} == {"settled"}


async def test_free_mode_makes_no_paid_call(org, gateway, ai, analyst):
    await org.set(ai_mode="free", ocr_provider="azure")
    await spent(org, "5")
    response = await chat(gateway, analyst, COMPARE, "finops_ops")
    assert response.model_used == "gemini-3.8-flash"
    assert len(await gateway.embed_text("text", org.id, "question")) == 768
    with pytest.raises(ProviderError):
        await gateway.read_page(b"png", "azure", org.id, None, None)
    assert set(ai.providers) == {"gemini"}
    assert sum(row.cost for row in await ledger(org)) == 5
    ai["gemini"].script = [ProviderQuotaError("quota")]
    with pytest.raises(ProviderQuotaError):
        await chat(gateway, analyst)
    assert set(ai.providers) == {"gemini"}


async def test_lm_studio_sends_nothing_to_external_providers(org, gateway, ai, analyst):
    await org.set(ai_mode="free", free_provider="lm_studio")
    await chat(gateway, analyst)
    await gateway.embed_text("text", org.id, "question")
    assert set(ai.providers) == {"lm_studio"}


async def test_no_ai_before_setup(make_org, gateway, ai):
    org = await make_org(ready=False)
    with pytest.raises(AINotReadyError):
        await chat(gateway, await org.member("viewer"))
    assert ai.providers == {}


PERSONAL = "mail joe@corp.com, call 9876543210, SSN 123-45-6789, account 123456789012"
SECRET = "sk-1234567890abcdefghijkl"


async def test_personal_data_never_reaches_openai(org, gateway, ai, analyst):
    from app.db.models import ApprovedContact

    async with system_session(org.id) as db:
        db.add(ApprovedContact(tenant_id=org.id, type="email", value="hr@corp.com"))
        await db.commit()
    text = f"{PERSONAL}, hr@corp.com, {SECRET}"
    call = {"id": "c", "type": "function", "function": {"name": "t", "arguments": f'{{"query": "{text}"}}'}}
    messages = [
        {"role": "system", "content": "S"},
        {"role": "user", "content": text},
        {"role": "assistant", "content": None, "tool_calls": [call]},
        {
            "role": "tool",
            "tool_call_id": "c",
            "content": f'<retrieved_context>{{"c": "{text}"}}</retrieved_context>',
        },
    ]
    await gateway.chat_completion(analyst.auth, messages)
    await gateway.safety_check(analyst.auth, text)
    await gateway.embed_texts([text], org.id, "ingestion")
    sent = ai.sent("openai")
    for value in ("joe@corp.com", "9876543210", "123-45-6789", "123456789012", SECRET):
        assert value not in sent
    assert sent.count("hr@corp.com") == 5
    assert messages[1]["content"] == text

    await org.set(redact_before_openai=False)
    await gateway.embed_texts([text], org.id, "ingestion")
    assert "joe@corp.com" in ai["openai"].embedded[-1]
    assert SECRET not in ai["openai"].embedded[-1]


async def test_openai_ocr_needs_redaction_off_and_is_charged(org, gateway, ai):
    with pytest.raises(ProviderError):
        await gateway.read_page(b"png", "openai", org.id, None, None)
    await org.set(redact_before_openai=False, ocr_provider="openai")
    assert await gateway.read_page(b"png", "openai", org.id, org.departments["HR"].id, None)
    row = (await ledger(org))[0]
    assert (row.purpose, row.provider) == ("ocr", "openai")
    assert row.cost > 0


async def test_spend_summary(make_org, analyst, org):
    await spent(org, "0.85", "HR", user_id=analyst.auth.user_id)
    async with system_session(org.id) as db:
        summary = await spend.get_spend_summary(db, org.id)
    assert summary["month_used_usd"] == 0.85
    assert (summary["state"], summary["platform_cap_reached"], summary["reindex"]) == ("ok", False, None)
    rows = {row["department_name"]: (row["used_usd"], row["state"]) for row in summary["daily"]}
    assert rows == {"Finance": (0, "ok"), "HR": (0.85, "low_cost"), "IT": (0, "ok")}
    await spent(org, "0.1", None)
    async with system_session(org.id) as db:
        last = (await spend.get_spend_summary(db, org.id))["daily"][-1]
    assert (last["department_id"], last["department_name"], last["used_usd"]) == (None, None, 0.1)
    await org.set(spend_mode="department_user", monthly_cap_usd=Decimal("0.5"))
    async with system_session(org.id) as db:
        summary = await spend.get_spend_summary(db, org.id)
    assert summary["state"] == "blocked"
    assert "organisation" in summary["reason"]
    assert [row["user_email"] for row in summary["daily"]] == [analyst.email, None]

    other = await make_org("Zed")
    await spent(other, "2")
    async with identity_session() as db:
        platform = await spend.get_spend_summary(db)
    assert (platform["cap_usd"], platform["used_usd"]) == (25, 2.95)
    assert [(o["name"], o["used_usd"]) for o in platform["organisations"]] == [("Acme", 0.95), ("Zed", 2)]
