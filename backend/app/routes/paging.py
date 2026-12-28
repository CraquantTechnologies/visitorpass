"""Cursors for lists ordered by a time and an id. A cursor holds nothing personal."""

import base64
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import Query
from pydantic import AfterValidator, Field


def encode_cursor(start: tuple[datetime, uuid.UUID] | None) -> str | None:
    """Where the next page starts, or None on the last one."""
    if start is None:
        return None
    return base64.urlsafe_b64encode(f"{start[0].isoformat()} {start[1]}".encode()).decode()


def _decode(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        moment, row_id = base64.urlsafe_b64decode(cursor).decode().split(" ")
        start = datetime.fromisoformat(moment), uuid.UUID(row_id)
    except ValueError:
        raise ValueError("not a cursor") from None
    if start[0].tzinfo is None:
        raise ValueError("not a cursor")
    return start


def decode_cursor(cursor: str | None) -> tuple[datetime, uuid.UUID] | None:
    return None if cursor is None else _decode(cursor)


def _is_cursor(cursor: str) -> str:
    _decode(cursor)
    return cursor


# In the address, and in a request's body.
Cursor = Annotated[str, Query(max_length=200), AfterValidator(_is_cursor)]
BodyCursor = Annotated[str, Field(max_length=200), AfterValidator(_is_cursor)]
