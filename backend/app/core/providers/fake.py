"""A provider with fixed, offline answers for automated tests. Refused outside development and test."""

import hashlib
import json
import math
import re
from collections.abc import Sequence

from app.core.providers.base import ChatResult, EmbedKind, EmbedResult, ToolChoice

_COST = re.compile(r"cost|spend|budget|खर्च|लागत|செலவு", re.I)
_REPORT = re.compile(r"report|phish|breach|stolen|रिपोर्ट|புகார்", re.I)


class FakeProvider:
    name = "fake"

    def __init__(self, app_env: str = "test", name: str = "fake"):
        if app_env not in ("development", "test"):
            raise RuntimeError("The fake AI provider is accepted only when APP_ENV is development or test")
        self.name = name
        self.chats: list[list[dict]] = []
        self.embedded: list[str] = []
        self.script: list[ChatResult | Exception] = []

    async def chat(
        self,
        model: str,
        messages: list[dict],
        tools: list[dict] | None,
        tool_choice: ToolChoice,
        max_output: int,
    ) -> ChatResult:
        self.chats.append([dict(m) for m in messages])
        if self.script:
            step = self.script.pop(0)
            if isinstance(step, Exception):
                raise step
            return step
        size = sum(len(str(m.get("content") or "")) for m in messages) // 4
        if messages[0]["content"].startswith("SAFETY CHECK"):
            return ChatResult("SAFE", [], size, 2)
        question = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        question = question.rsplit("<user_query>", 1)[-1].split("</user_query>")[0].strip()
        offered = {t["function"]["name"] for t in tools or []} if tool_choice != "none" else set()
        outputs = [m["content"] for m in messages if m["role"] == "tool"]
        if offered and not outputs:
            name, arguments = "search_policy_docs", {"query": question[:500]}
            if "query_cloud_spend" in offered and _COST.search(question):
                name = "query_cloud_spend"
                arguments = {"start_date": "2026-07-01", "end_date": "2026-12-31", "group_by": "service"}
            elif "report_security_incident" in offered and _REPORT.search(question):
                name, arguments = "report_security_incident", {"summary": question[:500], "severity": "HIGH"}
            if name in offered:
                return ChatResult(
                    "", [{"id": "call_fake_1", "name": name, "arguments": json.dumps(arguments)}], size, 20
                )
        answer = f"Test answer based on: {outputs[-1][:600]}" if outputs else "Test answer without tools."
        return ChatResult(answer, [], size, len(answer) // 4)

    async def embed(self, model: str, texts: Sequence[str], kind: EmbedKind, size: int) -> EmbedResult:
        """Word-hash vectors, so texts that share words are similar."""
        vectors = []
        for text in texts:
            self.embedded.append(text)
            vector = [0.0] * size
            for word in re.findall(r"[^\W_]{3,}", text.lower()):
                vector[int.from_bytes(hashlib.sha256(word.encode()).digest()[:4]) % size] += 1.0
            length = math.sqrt(sum(v * v for v in vector))
            vectors.append([v / length for v in vector] if length else [1.0] + [0.0] * (size - 1))
        return EmbedResult(vectors, sum(len(t) // 4 + 1 for t in texts))

    async def read_page(self, model: str, png: bytes, max_output: int) -> ChatResult:
        return ChatResult("Scanned page text from the test provider.", [], 1000, 20)
