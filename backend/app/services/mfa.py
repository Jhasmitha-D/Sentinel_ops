"""Authenticator app codes and one-time recovery codes."""

import hmac
import secrets
import time

import pyotp

from app.core.security import keyed_hash

ISSUER = "SentinelOps AI"
STEP_SECONDS = 30
RECOVERY_CODE_COUNT = 10


def new_secret() -> str:
    return pyotp.random_base32()


def otpauth_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=ISSUER)


def matching_step(secret: str, code: str, last_step: int | None) -> int | None:
    """The time step the code belongs to, or None. A step at or before last_step was already used."""
    now = int(time.time()) // STEP_SECONDS
    totp = pyotp.TOTP(secret)
    for step in (now - 1, now, now + 1):
        if hmac.compare_digest(totp.at(step * STEP_SECONDS).encode(), code.strip().encode()):
            return step if last_step is None or step > last_step else None
    return None


def _normal(code: str) -> str:
    return code.replace("-", "").replace(" ", "").lower()


def new_recovery_codes() -> tuple[list[str], list[str]]:
    """Codes to show once, and the hashes to store."""
    raw = [secrets.token_hex(5) for _ in range(RECOVERY_CODE_COUNT)]
    return [f"{code[:5]}-{code[5:]}" for code in raw], [hash_recovery_code(code) for code in raw]


def hash_recovery_code(code: str) -> str:
    return keyed_hash(f"recovery:{_normal(code)}")
