"""Request fields, and the CSV reply, used by more than one route."""

import re
import unicodedata
from typing import Annotated

from fastapi import Header, Response
from pydantic import AfterValidator, Field, SecretStr, StringConstraints

from app.csv_export import CsvFile


def _six_digits(value: SecretStr) -> SecretStr:
    if not re.fullmatch(r"[0-9]{6}", value.get_secret_value()):
        raise ValueError("must be 6 digits")
    return value


def no_control_characters(value: str) -> str:
    # PostgreSQL refuses a NUL, and the rest have no place in a name or a note.
    if any(unicodedata.category(c) == "Cc" and c != "\n" for c in value):
        raise ValueError("must not hold control characters")
    return value


def _plain_text(value: SecretStr) -> SecretStr:
    no_control_characters(value.get_secret_value())
    return value


# SecretStr keeps these out of reprs and tracebacks.
SixDigits = Annotated[SecretStr, AfterValidator(_six_digits)]
Token = Annotated[SecretStr, Field(max_length=2048)]
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[A-Za-z0-9_-]{8,64}$")]
# As typed; app.mobile checks it.
Mobile = Annotated[SecretStr, Field(min_length=1, max_length=32)]
# What an admin searches for. It can be a name or a mobile.
Search = Annotated[SecretStr, Field(max_length=100), AfterValidator(_plain_text)]


ShortText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
    AfterValidator(no_control_characters),
]
LongText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
    AfterValidator(no_control_characters),
]


def csv_response(file: CsvFile) -> Response:
    # A ready-made Response does not get the header that no_store sets.
    headers = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Disposition": f'attachment; filename="{file.name}"',
    }
    return Response(file.data, media_type="text/csv; charset=utf-8", headers=headers)
