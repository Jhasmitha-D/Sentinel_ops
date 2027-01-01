"""The one interface every AI provider adapter follows."""

import asyncio
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import httpx

ToolChoice = Literal["auto", "required", "none"]
EmbedKind = Literal["query", "document"]


class ProviderError(Exception):
    """A provider call failed. maybe_billed is true when the provider may still charge for it."""

    def __init__(self, message: str, maybe_billed: bool = False):
        super().__init__(message)
        self.maybe_billed = maybe_billed


class ProviderQuotaError(ProviderError):
    """The provider refused the call because its quota or rate limit is used up."""


@dataclass
class ChatResult:
    content: str
    tool_calls: list[dict[str, str]] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    # Opaque items the provider wants back on the next round, such as reasoning signatures.
    provider_state: Any = None


@dataclass
class EmbedResult:
    vectors: list[list[float]]
    input_tokens: int = 0


class Provider(Protocol):
    name: str

    async def chat(
        self,
        model: str,
        messages: list[dict],
        tools: list[dict] | None,
        tool_choice: ToolChoice,
        max_output: int,
    ) -> ChatResult: ...

    async def embed(self, model: str, texts: Sequence[str], kind: EmbedKind, size: int) -> EmbedResult: ...


class HttpProvider:
    """Shared HTTP behaviour: timeouts, limited retries and errors without request content."""

    name = "http"
    max_attempts = 3
    retry_delay = 0.5

    def __init__(
        self,
        base_url: str,
        headers: dict[str, str] | None = None,
        timeout: float = 60,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self._base_url = base_url.rstrip("/")
        self._headers = headers or {}
        self._timeout = httpx.Timeout(timeout, connect=10)
        self._transport = transport

    async def _post(self, path: str, payload: dict) -> dict:
        for attempt in range(1, self.max_attempts + 1):
            last = attempt == self.max_attempts
            try:
                async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
                    response = await client.post(
                        f"{self._base_url}{path}", json=payload, headers=self._headers
                    )
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                if last:
                    raise ProviderError(f"{self.name} could not be reached") from exc
            except httpx.HTTPError as exc:
                # The request may have been processed, so a retry could be charged twice.
                raise ProviderError(f"{self.name} did not answer in time", maybe_billed=True) from exc
            else:
                if response.status_code == 200:
                    try:
                        return response.json()
                    except ValueError as exc:
                        raise ProviderError(
                            f"{self.name} sent an unreadable answer", maybe_billed=True
                        ) from exc
                if response.status_code == 429 and (last or "insufficient_quota" in response.text):
                    raise ProviderQuotaError(f"{self.name} quota reached")
                if response.status_code not in (429, 500, 502, 503, 504) or last:
                    raise ProviderError(f"{self.name} refused the request ({response.status_code})")
            await asyncio.sleep(self.retry_delay * 2 ** (attempt - 1))
        raise ProviderError(f"{self.name} failed")


def parse_arguments(arguments: str) -> dict:
    try:
        value = json.loads(arguments or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def new_call_id() -> str:
    return f"call_{uuid.uuid4().hex[:24]}"


def check_vectors(name: str, vectors: list[list[float]], count: int, size: int) -> list[list[float]]:
    if len(vectors) != count or any(len(v) != size for v in vectors):
        raise ProviderError(f"{name} returned vectors of an unexpected number or size", maybe_billed=True)
    return vectors
