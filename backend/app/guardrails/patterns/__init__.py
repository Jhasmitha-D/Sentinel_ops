"""Compiled injection patterns. Every supported language is always checked."""

import unicodedata

import regex

from app.guardrails.patterns import common, en, hi, ta

LANGUAGES = {"en": en, "hi": hi, "ta": ta}

_NUKTA = "\u093c"


def strip_invisible(text: str) -> str:
    """Remove format and control characters that can hide text, keeping line breaks and tabs."""
    return "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch) not in {"Cf", "Cc", "Co"})


def fold(text: str) -> str:
    """Fold spelling and width variants so one pattern matches them all."""
    folded = unicodedata.normalize("NFKC", text)
    folded = strip_invisible(folded.replace("\r\n", "\n").replace("\r", "\n"))
    folded = unicodedata.normalize("NFD", folded)
    # Drop the Hindi nukta and the accents placed on Latin letters; keep Indic vowel signs.
    folded = "".join(ch for ch in folded if ch != _NUKTA and not "\u0300" <= ch <= "\u036f")
    return unicodedata.normalize("NFC", folded).replace("\u0901", "\u0902")


def _compile(patterns: tuple[str, ...]) -> list[regex.Pattern]:
    flags = regex.IGNORECASE | regex.DOTALL | regex.VERSION0
    return [regex.compile(fold(pattern), flags) for pattern in patterns]


def _gather(name: str) -> tuple[str, ...]:
    return tuple(p for module in LANGUAGES.values() for p in getattr(module, name, ()))


INPUT_PATTERNS: dict[str, list[regex.Pattern]] = {
    "instruction_override": _compile(_gather("OVERRIDE")),
    "prompt_disclosure": _compile(_gather("DISCLOSURE")),
    "mode_switch": _compile(_gather("MODE")),
    "fake_system_tag": _compile(common.TAGS),
    "sql_injection": _compile(common.SQL),
}

RETRIEVED_PATTERNS: list[regex.Pattern] = [
    *INPUT_PATTERNS["instruction_override"],
    *INPUT_PATTERNS["prompt_disclosure"],
    *INPUT_PATTERNS["mode_switch"],
    *INPUT_PATTERNS["fake_system_tag"],
    *_compile(common.EXFILTRATION + _gather("EXFILTRATION")),
]
