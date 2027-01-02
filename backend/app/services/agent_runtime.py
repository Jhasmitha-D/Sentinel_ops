"""The bounded agent loop behind the chat stream."""

import json
import logging
import re
import uuid
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.model_gateway import AINotReadyError, ModelGateway
from app.core.providers.base import ProviderError, ProviderQuotaError
from app.core.rate_limiter import RateLimitExceeded
from app.core.security import AuthContext
from app.db.models import Category
from app.db.session import tenant_session
from app.guardrails.artifact_scanner import sanitize_retrieved_chunk
from app.guardrails.input_guard import MAX_HISTORY_CHARS, inspect_user_input
from app.guardrails.output_guard import OutputPolicy, sanitize_model_output
from app.guardrails.patterns import fold
from app.playbooks.base import NOT_FOUND
from app.playbooks.loader import (
    Playbook,
    build_isolated_messages,
    load_playbook,
    select_playbook_name,
    wrap_tool_output,
)
from app.services import conversations
from app.services.audit_proof import compute_execution_proof_hash, record_security_event
from app.services.errors import ServiceError
from app.services.organisation import load_output_policy, load_tenant_settings
from app.services.spend import SpendLimitError
from app.services.texts import message
from app.toolbox.base import ToolInputError
from app.toolbox.registry import execute_authorized_tool, get_authorized_tool_schemas

logger = logging.getLogger(__name__)

MAX_ROUNDS = 3
MAX_CALLS_PER_ROUND = 4


def _sources(answer: str, chunks: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The passages to show as sources: those of the documents the answer names, or all when it names none."""
    text = fold(answer)

    def is_named(title: str) -> bool:
        title = fold(title).strip()
        # A short title in capitals, such as IT, is also an ordinary word, so its capitals must match.
        flags = 0 if len(title) <= 3 and title.isupper() else re.IGNORECASE
        return bool(title and re.search(rf"(?<!\w){re.escape(title)}(?!\w)", text, flags))

    named = {chunk_id: match for chunk_id, match in chunks.items() if is_named(match["title"])}
    return named or chunks


def _event(type_: str, **values: Any) -> str:
    return f"data: {json.dumps({'type': type_, **values}, ensure_ascii=False, default=str)}\n\n"


@dataclass
class _Run:
    """What one request collects while the loop runs."""

    auth: AuthContext
    db: AsyncSession
    gateway: ModelGateway
    playbook: Playbook
    policy: OutputPolicy
    language: str
    model_used: str
    tools_invoked: list[str] = field(default_factory=list)
    chunks: dict[str, dict[str, Any]] = field(default_factory=dict)
    draft_made: bool = False
    other_results: bool = False

    async def log(self, event_type: str, severity: str, **values: Any) -> str | None:
        return await record_security_event(
            db=self.db,
            tenant_id=self.auth.tenant_id,
            user_id=self.auth.user_id,
            event_type=event_type,
            severity=severity,
            **values,
        )


async def _call_tool(run: _Run, call: dict[str, str]) -> dict[str, Any]:
    """Run one tool call. Errors become data for the model, without internal details."""
    name = call["name"]
    try:
        output = await execute_authorized_tool(
            name, call["arguments"], run.auth, run.db, run.gateway, playbook=run.playbook.name
        )
    except PermissionError as exc:
        await run.db.rollback()
        await run.log("RBAC_DENIED", "HIGH", playbook_used=run.playbook.name, details={"tool": name[:100]})
        return {"error": str(exc)}
    except (ToolInputError, ServiceError) as exc:
        await run.db.rollback()
        return {"error": str(exc)}
    except RateLimitExceeded:
        await run.db.rollback()
        return {"error": "Too many incident drafts were prepared in the last hour. Try again later."}
    except (SpendLimitError, ProviderError, AINotReadyError):
        raise
    except Exception:
        logger.exception("Tool %s failed", name)
        await run.db.rollback()
        return {"error": "The tool could not complete the request."}
    if "matches" not in output:
        run.other_results = True
    for match in output.get("matches", []):
        match["content"], flagged = sanitize_retrieved_chunk(match["content"])
        match["title"], title_flagged = sanitize_retrieved_chunk(match["title"])
        run.chunks.setdefault(match["chunk_id"], match)
        if flagged or title_flagged:
            await run.log("INDIRECT_RAG_SANITIZED", "HIGH", details={"chunk_id": match["chunk_id"]})
    return output


async def _agent_loop(run: _Run, messages: list[dict], query: str) -> AsyncGenerator[str, None]:
    """Yield progress events; the last item is the draft answer as a plain AnswerText."""
    tools = get_authorized_tool_schemas(run.auth, run.playbook.name)
    for round_number in range(1, MAX_ROUNDS + 1):
        yield _event("progress", stage="searching" if round_number == 1 and tools else "writing")
        choice = "auto"
        if round_number == MAX_ROUNDS:
            choice = "none"
        elif round_number == 1 and run.playbook.requires_tool:
            choice = "required"
        # Ends the audit lock and gives the connection back while the model works.
        await run.db.commit()
        response = await run.gateway.chat_completion(
            auth=run.auth,
            messages=messages,
            tier="synthesis",
            tools=tools or None,
            playbook=run.playbook.name,
            query=query,
            tool_choice=choice,
        )
        run.model_used = response.model_used
        if not response.tool_calls or round_number == MAX_ROUNDS:
            yield _AnswerText(response.content)
            return
        calls = response.tool_calls[:MAX_CALLS_PER_ROUND]
        # A provider's own items are only valid while every call in them gets an answer.
        state = response.provider_state if len(calls) == len(response.tool_calls) else None
        messages.append(
            {
                "role": "assistant",
                "content": response.content or None,
                "tool_calls": [
                    {
                        "id": call["id"],
                        "type": "function",
                        "function": {"name": call["name"], "arguments": call["arguments"]},
                    }
                    for call in calls
                ],
                "provider_state": state,
            }
        )
        for call in calls:
            run.tools_invoked.append(call["name"][:100])
            yield _event("tool_call", tool=call["name"][:100])
            output = await _call_tool(run, call)
            await run.db.commit()
            if draft := output.get("draft"):
                run.draft_made = True
                yield _event("incident_draft", **draft)
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": wrap_tool_output(output)})


class _AnswerText(str):
    """The model's text before the output checks. It is never sent as it is."""


async def _checked_history(
    db: AsyncSession,
    auth: AuthContext,
    history_on: bool,
    conversation_id: uuid.UUID | None,
    history: Sequence[dict],
) -> tuple[list[dict], str | None]:
    """Earlier turns and, when one fails the input checks, the reason."""
    if history_on:
        # The stored conversation is used and anything the browser resent is ignored.
        turns = await conversations.recent_turns(db, conversation_id) if conversation_id else []
        return [t for t in turns if not inspect_user_input(t["content"], MAX_HISTORY_CHARS).blocked], None
    turns = list(history)[-conversations.HISTORY_ENTRIES :]
    for turn in turns:
        if turn.get("role") not in ("user", "assistant"):
            return [], "history_role"
        result = inspect_user_input(turn.get("content") or "", MAX_HISTORY_CHARS)
        if result.blocked:
            return [], f"history_{result.reason}"
    return turns, None


async def run_sentinel_agent_stream(
    user_query: str,
    auth: AuthContext,
    history: Sequence[dict[str, str]] | None = None,
    *,
    language: str | None = None,
    conversation_id: uuid.UUID | None = None,
    gateway: ModelGateway | None = None,
) -> AsyncGenerator[str, None]:
    """Yield the design section 24 events. The database session lives inside this generator."""
    language = language or auth.language
    try:
        async with tenant_session(auth) as db:
            stream = _answer(
                db, user_query, auth, history or (), language, conversation_id, gateway or ModelGateway()
            )
            async for event in stream:
                yield event
    except SpendLimitError as exc:
        await _log_failure(auth, "SPEND_BLOCKED", "MEDIUM", {"scope": exc.scope})
        yield _event("limit", message=message(f"limit_{exc.scope}", language))
    except ProviderQuotaError:
        yield _event("limit", message=message("provider_quota", language))
    except AINotReadyError:
        yield _event("error", message=message("not_ready", language))
    except ProviderError as exc:
        logger.warning("AI provider error: %s", exc)
        yield _event("error", message=message("provider_error", language))
    except Exception:
        logger.exception("Chat request failed")
        yield _event("error", message=message("error", language))


async def _log_failure(auth: AuthContext, event_type: str, severity: str, details: dict) -> None:
    async with tenant_session(auth) as db:
        await record_security_event(
            db=db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            event_type=event_type,
            severity=severity,
            details=details,
        )
        await db.commit()


async def _answer(
    db: AsyncSession,
    user_query: str,
    auth: AuthContext,
    history: Sequence[dict[str, str]],
    language: str,
    conversation_id: uuid.UUID | None,
    gateway: ModelGateway,
) -> AsyncGenerator[str, None]:
    settings = await load_tenant_settings(db, auth.tenant_id)
    policy = await load_output_policy(db, auth.tenant_id)

    async def blocked(reason: str | None) -> str:
        await record_security_event(
            db=db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            event_type="PROMPT_INJECTION_BLOCKED",
            severity="HIGH",
            details={"reason": reason},
        )
        await db.commit()
        return _event("blocked", message=message("blocked", language))

    if settings.chat_history:
        conversation_id = conversation_id or uuid.uuid4()
    yield _event("progress", stage="checking")

    guard = inspect_user_input(user_query)
    if guard.blocked:
        yield await blocked(guard.reason)
        return
    turns, problem = await _checked_history(db, auth, settings.chat_history, conversation_id, history)
    if problem:
        yield await blocked(problem)
        return
    if settings.safety_check:
        await db.commit()
        resent = [] if settings.chat_history else [t["content"] for t in turns if t["role"] == "user"]
        if not await gateway.safety_check(auth, "\n".join([*resent, user_query])):
            yield await blocked("safety_check")
            return

    rows = await db.execute(
        select(Category.name, Category.playbook).where(Category.tenant_id == auth.tenant_id)
    )
    name = select_playbook_name(user_query, auth, [tuple(row) for row in rows.all()])
    try:
        playbook = load_playbook(name, auth)
    except PermissionError:
        await record_security_event(
            db=db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            event_type="RBAC_DENIED",
            severity="HIGH",
            playbook_used=name,
            details={"playbook": name},
        )
        await db.commit()
        yield _event("answer", content=message("forbidden", language))
        return

    provider = gateway.provider_name(settings)
    model = gateway.resolve_deployment("synthesis", name, user_query, provider=provider)
    run = _Run(auth, db, gateway, playbook, policy, language, model)
    today = datetime.now(ZoneInfo(settings.timezone or "UTC")).date()
    messages = build_isolated_messages(playbook, user_query, auth, turns, language, today)
    draft = ""
    async for item in _agent_loop(run, messages, user_query):
        if isinstance(item, _AnswerText):
            draft = str(item)
        else:
            yield item

    yield _event("progress", stage="reviewing")
    not_found = draft.strip(" .\n\"'`") == NOT_FOUND
    if not_found or (playbook.requires_tool and not run.chunks and not run.other_results):
        # Nothing supports an answer, so the model's own text is not used.
        draft = message("nothing_found", language)
    elif run.draft_made:
        draft = f"{draft}\n\n{message('confirm', language)}".strip()
    # An answer to several questions may hold the marker for the part without a document.
    draft = draft.replace(NOT_FOUND, message("nothing_found", language))
    answer, redacted = sanitize_model_output(
        draft.strip() or message("incomplete", language), auth.tenant_id, policy
    )
    if redacted:
        await run.log("PII_REDACTED", "MEDIUM", playbook_used=name)

    chunk_ids = list(run.chunks)
    proof = compute_execution_proof_hash(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        playbook_used=name,
        model_routed=run.model_used,
        tools_invoked=run.tools_invoked,
        cited_chunk_ids=chunk_ids,
        user_query=user_query,
        final_response=answer,
    )
    final_proof = await run.log(
        "REQUEST_COMPLETED",
        "LOW",
        playbook_used=name,
        model_routed=run.model_used,
        tools_invoked=run.tools_invoked,
        proof_hash=proof,
        details={"cited_chunks": len(chunk_ids), "pii_redacted": redacted},
    )
    if settings.chat_history:
        question, _ = sanitize_model_output(user_query, auth.tenant_id, policy)
        await conversations.store_turn(db, auth, conversation_id, language, question, answer)
    await db.commit()

    if settings.chat_history:
        # Only now does the conversation exist. A blocked first question must not leave an id that cannot be used.
        yield _event("conversation", conversation_id=str(conversation_id))
    yield _event("answer", content=answer)
    if settings.citations and run.chunks and not not_found:
        cited: dict[tuple[str, int], dict[str, Any]] = {}
        for chunk_id, match in _sources(draft, run.chunks).items():
            title, _ = sanitize_model_output(match["title"], auth.tenant_id, policy)
            cited.setdefault(
                (title, match["version"]), {"title": title, "version": match["version"], "chunk_id": chunk_id}
            )
        yield _event("citations", citations=list(cited.values()))
    yield _event(
        "proof", proof_hash=final_proof or proof, playbook=name, tools=run.tools_invoked, model=run.model_used
    )
