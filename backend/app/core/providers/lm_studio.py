"""LM Studio adapter: an OpenAI-compatible server on the developer's own computer. Development only."""

from collections.abc import Sequence

from app.core.providers.base import (
    ChatResult,
    EmbedKind,
    EmbedResult,
    HttpProvider,
    ToolChoice,
    check_vectors,
    new_call_id,
)


class LMStudioProvider(HttpProvider):
    name = "lm_studio"

    def __init__(self, base_url: str, app_env: str, **kwargs):
        if app_env != "development":
            raise RuntimeError("LM Studio is accepted only when APP_ENV is development")
        kwargs.setdefault("timeout", 180)
        super().__init__(base_url, **kwargs)

    async def chat(
        self,
        model: str,
        messages: list[dict],
        tools: list[dict] | None,
        tool_choice: ToolChoice,
        max_output: int,
    ) -> ChatResult:
        plain = [{k: v for k, v in m.items() if k != "provider_state"} for m in messages]
        payload: dict = {"model": model, "messages": plain, "max_tokens": max_output}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice
        body = await self._post("/chat/completions", payload)
        message = body["choices"][0]["message"]
        calls = [
            {
                "id": call.get("id") or new_call_id(),
                "name": call["function"]["name"],
                "arguments": call["function"].get("arguments") or "{}",
            }
            for call in message.get("tool_calls") or []
        ]
        usage = body.get("usage") or {}
        return ChatResult(
            message.get("content") or "",
            calls,
            usage.get("prompt_tokens") or 0,
            usage.get("completion_tokens") or 0,
        )

    async def embed(self, model: str, texts: Sequence[str], kind: EmbedKind, size: int) -> EmbedResult:
        # Nomic's models are trained with these task names and find the wrong passages without them.
        prefix = f"search_{kind}: " if "nomic" in model.lower() else ""
        body = await self._post("/embeddings", {"model": model, "input": [prefix + text for text in texts]})
        vectors = [row["embedding"] for row in sorted(body.get("data") or [], key=lambda row: row["index"])]
        tokens = int((body.get("usage") or {}).get("total_tokens") or 0)
        return EmbedResult(check_vectors(self.name, vectors, len(texts), size), tokens)
