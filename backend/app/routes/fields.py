"""Request fields used by more than one route."""

import re
import unicodedata
from typing import Annotated

from fastapi import Header
from pydantic import AfterValidator, Field, SecretStr, StringConstraints


def _six_digits(value: SecretStr) -> SecretStr:
    if not re.fullmatch(r"[0-9]{6}", value.get_secret_value()):
        raise ValueError("must be 6 digits")
    return value


def _no_control_characters(value: str) -> str:
    # PostgreSQL refuses a NUL, and the rest have no place in a name or a note.
    if any(unicodedata.category(c) == "Cc" and c != "\n" for c in value):
        raise ValueError("must not hold control characters")
    return value


# SecretStr keeps these out of reprs and tracebacks.
SixDigits = Annotated[SecretStr, AfterValidator(_six_digits)]
Token = Annotated[SecretStr, Field(max_length=2048)]
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[A-Za-z0-9_-]{8,64}$")]
# As typed; app.mobile checks it.
Mobile = Annotated[SecretStr, Field(min_length=1, max_length=32)]


ShortText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
    AfterValidator(_no_control_characters),
]
LongText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
    AfterValidator(_no_control_characters),
]
