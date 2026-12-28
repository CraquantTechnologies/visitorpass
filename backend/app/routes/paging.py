"""Cursors for lists ordered by a time and an id or number. A cursor holds nothing personal."""

import base64
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Annotated

from fastapi import Query
from pydantic import AfterValidator, Field

# The largest number PostgreSQL's bigint holds.
_MAX_SEQ = 2**63 - 1


def encode_cursor(start: tuple[datetime, uuid.UUID | int] | None) -> str | None:
    """Where the next page starts, or None on the last one."""
    if start is None:
        return None
    return base64.urlsafe_b64encode(f"{start[0].isoformat()} {start[1]}".encode()).decode()


def _decode[Key](cursor: str, key: Callable[[str], Key]) -> tuple[datetime, Key]:
    try:
        moment, row_key = base64.urlsafe_b64decode(cursor).decode().split(" ")
        start = datetime.fromisoformat(moment), key(row_key)
    except ValueError:
        raise ValueError("not a cursor") from None
    if start[0].tzinfo is None:
        raise ValueError("not a cursor")
    return start


def _seq(text: str) -> int:
    seq = int(text)
    if not 1 <= seq <= _MAX_SEQ:
        raise ValueError("out of range")
    return seq


def decode_cursor(cursor: str | None) -> tuple[datetime, uuid.UUID] | None:
    return None if cursor is None else _decode(cursor, uuid.UUID)


def decode_seq_cursor(cursor: str | None) -> tuple[datetime, int] | None:
    return None if cursor is None else _decode(cursor, _seq)


def _is_cursor(cursor: str) -> str:
    _decode(cursor, uuid.UUID)
    return cursor


def _is_seq_cursor(cursor: str) -> str:
    _decode(cursor, _seq)
    return cursor


# In the address, and in a request's body.
Cursor = Annotated[str, Query(max_length=200), AfterValidator(_is_cursor)]
BodyCursor = Annotated[str, Field(max_length=200), AfterValidator(_is_cursor)]
# For the audit trail, whose events have numbers.
SeqCursor = Annotated[str, Field(max_length=200), AfterValidator(_is_seq_cursor)]
