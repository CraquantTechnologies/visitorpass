"""Idempotency keys for gate actions: a retry gets the first answer and changes nothing.

The caller must hold the guard's row lock, which makes the guard's requests run one by one.
Only successes are remembered, so a refused request can be corrected and sent again.
"""

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import Refusal
from app.models import IdempotencyKey, User
from app.security import digests_match
from app.settings import get_settings

KEY_REUSED = Refusal(409, "idempotency_key_reused")
KEY_EXPIRED = Refusal(409, "idempotency_key_expired")


def find_response(
    session: Session, user: User, key: str, request_hash: bytes, now: datetime
) -> dict[str, Any] | Refusal | None:
    """The stored response, a refusal, or None if the key is new."""
    row = session.scalars(
        select(IdempotencyKey).where(IdempotencyKey.user_id == user.id, IdempotencyKey.key == key)
    ).one_or_none()
    if row is None:
        return None
    if not digests_match(row.request_hash, request_hash):
        return KEY_REUSED
    # Never run it again: that would make a second visit.
    return row.response if row.expires_at > now else KEY_EXPIRED


def store_response(
    session: Session,
    user: User,
    key: str,
    request_hash: bytes,
    response: dict[str, Any],
    now: datetime,
) -> None:
    """Remember a response. It must hold ids, codes and times only, never personal data."""
    session.add(
        IdempotencyKey(
            id=uuid.uuid4(),
            tenant_id=user.tenant_id,
            created_at=now,
            user_id=user.id,
            key=key,
            request_hash=request_hash,
            response=response,
            expires_at=now + timedelta(hours=get_settings().idempotency_ttl_hours),
        )
    )
