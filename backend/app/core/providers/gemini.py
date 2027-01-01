"""Gemini adapter for Free mode, over the generateContent and batchEmbedContents REST methods."""

import json
from collections.abc import Sequence

from app.core.providers.base import (
    ChatResult,
    EmbedKind,
    EmbedResult,
    HttpProvider,
    ProviderError,
    ToolChoice,
    check_vectors,
    new_call_id,
    parse_arguments,
)

_EMBED_PREFIX = {"query": "task: search result | query: ", "document": "title: none | text: "}
_MODES = {"auto": "AUTO", "required": "ANY", "none": "NONE"}


def _to_contents(messages: list[dict]) -> tuple[str, list[dict]]:
    system: list[str] = []
    contents: list[dict] = []
    names: dict[str, str] = {}

    def add(role: str, parts: list[dict]) -> None:
        if contents and contents[-1]["role"] == role:
            contents[-1]["parts"].extend(parts)
        else:
            contents.append({"role": role, "parts": list(parts)})

    for message in messages:
        role = message["role"]
        if role == "system":
            system.append(message["content"])
        elif role == "tool":
            call_id = message["tool_call_id"]
            response = parse_arguments(message["content"]) or {"result": message["content"]}
            add("user", [{"functionResponse": {"id": call_id, "name": names[call_id], "response": response}}])
        elif role == "assistant":
            state = message.get("provider_state") or {}
            parts: list[dict] = [{"text": message["content"]}] if message.get("content") else []
            for call in message.get("tool_calls") or []:
                name, arguments = call["function"]["name"], call["function"]["arguments"]
                names[call["id"]] = name
                part: dict = {
                    "functionCall": {"id": call["id"], "name": name, "args": parse_arguments(arguments)}
                }
                # Gemini requires the signature of each call to come back unchanged.
                if call["id"] in state:
                    part["thoughtSignature"] = state[call["id"]]
                parts.append(part)
            add("model", parts)
        else:
            add("user", [{"text": message["content"]}])
    return "\n\n".join(system), contents


class GeminiProvider(HttpProvider):
    name = "gemini"

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        effort: str = "low",
        **kw,
    ):
        super().__init__(base_url, {"x-goog-api-key": api_key}, **kw)
        self._effort = effort

    async def chat(
        self,
        model: str,
        messages: list[dict],
        tools: list[dict] | None,
        tool_choice: ToolChoice,
        max_output: int,
    ) -> ChatResult:
        system, contents = _to_contents(messages)
        config: dict = {"maxOutputTokens": max_output}
        if self._effort:
            config["thinkingConfig"] = {"thinkingLevel": self._effort}
        payload: dict = {"contents": contents, "generationConfig": config}
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        if tools:
            declarations = [
                {
                    "name": t["function"]["name"],
                    "description": t["function"]["description"],
                    "parametersJsonSchema": t["function"]["parameters"],
                }
                for t in tools
            ]
            payload["tools"] = [{"functionDeclarations": declarations}]
            payload["toolConfig"] = {"functionCallingConfig": {"mode": _MODES[tool_choice]}}
        body = await self._post(f"/models/{model}:generateContent", payload)
        candidates = body.get("candidates") or []
        if not candidates:
            raise ProviderError("gemini returned no answer")
        text: list[str] = []
        calls: list[dict[str, str]] = []
        state: dict[str, str] = {}
        for part in (candidates[0].get("content") or {}).get("parts") or []:
            if "functionCall" in part:
                call = part["functionCall"]
                call_id = call.get("id") or new_call_id()
                arguments = json.dumps(call.get("args") or {}, ensure_ascii=False)
                calls.append({"id": call_id, "name": call["name"], "arguments": arguments})
                if part.get("thoughtSignature"):
                    state[call_id] = part["thoughtSignature"]
            elif part.get("text") and not part.get("thought"):
                text.append(part["text"])
        usage = body.get("usageMetadata") or {}
        output = int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0)
        return ChatResult(
            "".join(text), calls, int(usage.get("promptTokenCount") or 0), output, state or None
        )

    async def embed(self, model: str, texts: Sequence[str], kind: EmbedKind, size: int) -> EmbedResult:
        requests = [
            {
                "model": f"models/{model}",
                "content": {"parts": [{"text": _EMBED_PREFIX[kind] + text}]},
                "outputDimensionality": size,
            }
            for text in texts
        ]
        body = await self._post(f"/models/{model}:batchEmbedContents", {"requests": requests})
        vectors = [row["values"] for row in body.get("embeddings") or []]
        tokens = int((body.get("usageMetadata") or {}).get("promptTokenCount") or 0)
        return EmbedResult(check_vectors(self.name, vectors, len(texts), size), tokens)
