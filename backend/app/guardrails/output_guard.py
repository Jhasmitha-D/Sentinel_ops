"""Removes secrets, other organisations' ids and personal data from text."""

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
from typing import Any

import regex

PERSONAL_DATA_TYPES = frozenset({"email", "national_id", "phone", "bank"})


def _digits(value: str) -> str:
    return "".join(str(int(ch)) for ch in value if ch.isdigit())


@dataclass(frozen=True)
class OutputPolicy:
    """What an organisation redacts. The default is strict, with no approved contacts."""

    redaction_types: frozenset[str] = PERSONAL_DATA_TYPES
    approved_contacts: frozenset[str] = frozenset()

    @cached_property
    def approved_emails(self) -> frozenset[str]:
        return frozenset(value.strip().lower() for value in self.approved_contacts if "@" in value)

    @cached_property
    def approved_phones(self) -> frozenset[str]:
        return frozenset(_digits(v) for v in self.approved_contacts if "@" not in v and len(_digits(v)) >= 5)

    def allows_phone(self, value: str) -> bool:
        found = _digits(value)
        for approved in self.approved_phones:
            short, long = sorted((found, approved), key=len)
            # The same number may be written with or without its country code or leading zero.
            if short == long or (len(short.lstrip("0")) >= 10 and long.endswith(short.lstrip("0"))):
                return True
        return False


STRICT_POLICY = OutputPolicy()
SECRETS_ONLY = OutputPolicy(redaction_types=frozenset())

_I = regex.IGNORECASE
_SECRETS = [
    regex.compile(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----|\Z)",
        regex.DOTALL,
    ),
    regex.compile(r"\b(?:sk|pk|rk)[-_][A-Za-z0-9_-]{16,}"),
    regex.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    regex.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
    regex.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"),
    regex.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    regex.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"),
    regex.compile(r"(?<=\bAccountKey=)[A-Za-z0-9+/=]{20,}", _I),
    regex.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{12,}", _I),
    regex.compile(
        r"(?<=\b(?:api[_ -]?key|secret(?:[_ -]?key)?|access[_ -]?token|client[_ -]?secret|password|passwd|pwd)"
        r"\s{0,3}[:=]\s{0,3}[\"']?)[^\s\"',;<>\[\]]{8,}",
        _I,
    ),
]
_UUID = regex.compile(
    r"(?<![0-9a-f])[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}(?![0-9a-f])", _I
)
_INVISIBLE = regex.compile(r"[\u00ad\u200b\u200e\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")

_EMAIL = regex.compile(r"[\p{L}\p{N}._%+'-]+@[\p{L}\p{N}-]+(?:\.[\p{L}\p{N}\p{M}-]+)+")
_NATIONAL_ID = [
    regex.compile(r"(?<![\d.,-])\d{3}[- ]\d{2}[- ]\d{4}(?![\d-])"),  # US SSN
    regex.compile(r"(?<![\d.,+-])(?:\d{4}([ -])\d{4}\1\d{4}|[2-9]\d{11})(?![\d]|[ -]\d{4})"),  # Aadhaar
    regex.compile(r"(?<![A-Z0-9])[A-Z]{3}[ABCFGHLJPTK][A-Z]\d{4}[A-Z](?![A-Z0-9])", _I),  # PAN
]
_IBAN = regex.compile(r"(?<![A-Z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?(?![A-Z0-9])")
_CARD = regex.compile(r"(?<![\d.,+-])\d(?:[ -]?\d){12,18}(?![\d])")
_IFSC = regex.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
_ACCOUNT = regex.compile(
    r"((?:account|acct|a/c|bank|routing|sort\s*code|iban|खाता|खाते|अकाउंट|கணக்கு|வங்கி)"
    r"[^\d\n]{0,30})(\d(?:[ -]?\d){7,17})(?!\d)",
    _I,
)
_PHONE = [
    regex.compile(r"(?<![\w.,])\+\d{1,3}[ ().-]{0,2}\d(?:[ ().-]{0,2}\d){6,12}(?!\d)"),
    regex.compile(r"(?<![\w.,+-])(?:0|91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?![\d]|[.,]\d)"),  # Indian mobile
    regex.compile(r"(?<![\w.,+-])(?:0|91[ -]?)?[6-9]\d{2}[ -]\d{3}[ -]\d{4}(?![\d])"),
    regex.compile(r"(?<![\w.,+-])(?:1[ .-])?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}(?![\d])"),
    regex.compile(r"(?<![\w.,+-])\(?0\d{2,4}\)?[ -]\d{6,8}(?![\d])"),  # Indian landline
    regex.compile(r"(?<![\w.,+-])1[89]00[ -]\d{2,4}[ -]\d{3,4}(?:[ -]\d{1,4})?(?![\d])"),
]


def _luhn(number: str) -> bool:
    total = 0
    for index, ch in enumerate(reversed(number)):
        digit = int(ch) * (2 if index % 2 else 1)
        total += digit - 9 if digit > 9 else digit
    return total % 10 == 0


def _iban_valid(value: str) -> bool:
    compact = value.replace(" ", "")
    if not 15 <= len(compact) <= 34 or not compact.isascii():
        return False
    moved = compact[4:] + compact[:4]
    return int("".join(str(int(ch, 36)) for ch in moved)) % 97 == 1


class _Redactor:
    def __init__(self, policy: OutputPolicy, tenant_id: uuid.UUID | str | None, foreign_ids: bool):
        self.policy = policy
        self.tenant = uuid.UUID(str(tenant_id)) if tenant_id else None
        self.foreign_ids = foreign_ids
        self.changed = False

    def _sub(
        self, pattern: regex.Pattern, label: str, text: str, keep: Callable[[str], bool] | None = None
    ) -> str:
        def replace(match: regex.Match) -> str:
            if keep and keep(match.group()):
                return match.group()
            self.changed = True
            return f"[REDACTED-{label}]"

        return pattern.sub(replace, text)

    def run(self, text: str) -> str:
        text = _INVISIBLE.sub("", text)
        for pattern in _SECRETS:
            text = self._sub(pattern, "SECRET", text)
        # Ids are set aside, so the number patterns below cannot damage the ones that stay.
        kept: list[str] = []

        def hold(match: regex.Match) -> str:
            if self.foreign_ids and uuid.UUID(match.group()) != self.tenant:
                self.changed = True
                return "[REDACTED-ID]"
            kept.append(match.group())
            return f"\ue000{chr(0xE100 + len(kept) - 1)}\ue001"

        text = regex.sub(r"[\ue000-\uf8ff]", "", text)
        text = _UUID.sub(hold, text)
        types = self.policy.redaction_types
        if "email" in types:
            text = self._sub(_EMAIL, "EMAIL", text, lambda v: v.lower() in self.policy.approved_emails)
        keep_phone = self.policy.allows_phone
        if "bank" in types:
            text = self._sub(_IBAN, "BANK", text, lambda v: not _iban_valid(v))
            text = self._sub(_IFSC, "BANK", text)
            text = self._sub(_CARD, "BANK", text, lambda v: not _luhn(_digits(v)) or keep_phone(v))

            def account(match: regex.Match) -> str:
                self.changed = True
                return f"{match.group(1)}[REDACTED-BANK]"

            text = _ACCOUNT.sub(account, text)
        if "phone" in types:
            text = self._sub(_PHONE[0], "PHONE", text, keep_phone)
        if "national_id" in types:
            for pattern in _NATIONAL_ID:
                text = self._sub(pattern, "NATIONAL-ID", text, keep_phone)
        if "phone" in types:
            for pattern in _PHONE[1:]:
                text = self._sub(pattern, "PHONE", text, keep_phone)
        return regex.sub(r"\ue000(.)\ue001", lambda m: kept[ord(m.group(1)) - 0xE100], text)

    def value(self, item: Any) -> Any:
        if isinstance(item, str):
            return self.run(item)
        if isinstance(item, list):
            return [self.value(v) for v in item]
        if isinstance(item, dict):
            return {k: self.value(v) for k, v in item.items()}
        return item


def sanitize_model_output(
    text: str, tenant_id: uuid.UUID | str, policy: OutputPolicy | None = None
) -> tuple[str, bool]:
    """Return safe text and whether anything was removed. No policy means the strict one."""
    redactor = _Redactor(policy or STRICT_POLICY, tenant_id, foreign_ids=True)
    return redactor.run(text or ""), redactor.changed


def redact_for_provider(text: str, policy: OutputPolicy) -> str:
    """Remove secrets and the policy's personal data from text about to leave for a provider."""
    try:
        parsed = json.loads(text) if text[:1] in "{[" else None
    except ValueError:
        parsed = None
    redactor = _Redactor(policy, None, foreign_ids=False)
    if parsed is not None:
        return json.dumps(redactor.value(parsed), ensure_ascii=False)
    return redactor.run(text)
