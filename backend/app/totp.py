"""Time-based one-time codes for authenticator apps (RFC 6238), with the standard library.

SHA-1, 6 digits and 30 seconds, because some authenticator apps ignore any other choice.
Nothing here logs. Never put a secret, a link or a code in a log line or an exception.
"""

import base64
import hashlib
import hmac
from datetime import datetime
from urllib.parse import quote, urlencode

DIGITS = 6
STEP_SECONDS = 30
# Steps accepted before and after the current one, for a phone whose clock is a little off.
WINDOW = 1
_ISSUER = "VisitorPass"


def step_at(now: datetime) -> int:
    return int(now.timestamp()) // STEP_SECONDS


def code_at(secret: bytes, step: int) -> str:
    digest = hmac.new(secret, step.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = int.from_bytes(digest[offset : offset + 4], "big") & 0x7FFFFFFF
    return f"{number % 10**DIGITS:0{DIGITS}d}"


def matching_step(secret: bytes, code: str, now: datetime, last_step: int | None) -> int | None:
    """The step this code belongs to, or None if it is wrong.

    Steps up to last_step are refused, so a code works once, even inside its window.
    """
    current = step_at(now)
    found = None
    for step in range(current - WINDOW, current + WINDOW + 1):
        matches = hmac.compare_digest(code_at(secret, step).encode(), code.encode())
        if matches and (last_step is None or step > last_step):
            found = step
    return found


def secret_text(secret: bytes) -> str:
    """The secret as an authenticator app takes it when it is typed."""
    return base64.b32encode(secret).decode().rstrip("=")


def otpauth_uri(secret: bytes, *, tenant_code: str, user_code: str) -> str:
    """The link an authenticator app opens, or reads from a QR code."""
    label = quote(f"{_ISSUER}:{user_code}@{tenant_code}", safe=":")
    query = {
        "secret": secret_text(secret),
        "issuer": _ISSUER,
        "algorithm": "SHA1",
        "digits": DIGITS,
        "period": STEP_SECONDS,
    }
    return f"otpauth://totp/{label}?{urlencode(query)}"
