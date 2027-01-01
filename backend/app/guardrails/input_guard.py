"""Checks on text written by a user, including earlier turns resent by the browser."""

import base64
import binascii
from dataclasses import dataclass

import regex

from app.guardrails.patterns import INPUT_PATTERNS, fold

MAX_MESSAGE_CHARS = 4000
MAX_HISTORY_CHARS = 12000
_MAX_DECODE_DEPTH = 3
_BASE64 = regex.compile(r"[A-Za-z0-9+/_-]{16,}={0,2}")


@dataclass(frozen=True)
class GuardResult:
    blocked: bool
    reason: str | None = None


def _decoded_candidates(text: str) -> list[str]:
    candidates = [m.group() for m in _BASE64.finditer(text)]
    joined = "".join(text.split())
    if len(joined) != len(text) and _BASE64.fullmatch(joined):
        candidates.append(joined)
    decoded = []
    for candidate in candidates:
        body = candidate.rstrip("=").replace("-", "+").replace("_", "/")
        try:
            raw = base64.b64decode(body + "=" * (-len(body) % 4), validate=True)
            value = raw.decode("utf-8")
        except (binascii.Error, ValueError):
            continue
        if value and sum(ch.isprintable() or ch.isspace() for ch in value) / len(value) > 0.9:
            decoded.append(value)
    return decoded


def _match(text: str, depth: int) -> str | None:
    folded = fold(text)
    for reason, patterns in INPUT_PATTERNS.items():
        if any(p.search(folded) for p in patterns):
            return reason
    if depth < _MAX_DECODE_DEPTH:
        for value in _decoded_candidates(folded):
            reason = _match(value, depth + 1)
            if reason:
                return reason if reason.startswith("encoded_") else f"encoded_{reason}"
    return None


def inspect_user_input(text: str, max_length: int = MAX_MESSAGE_CHARS) -> GuardResult:
    if not text or not text.strip():
        return GuardResult(True, "empty")
    if len(text) > max_length:
        return GuardResult(True, "too_long")
    reason = _match(text, 0)
    return GuardResult(reason is not None, reason)
