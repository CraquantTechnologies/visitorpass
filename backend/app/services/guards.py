"""Shared pieces of sign-in: loading a guard, lockout, and audit events. Admins use the last two.

Lock order in every transaction, so two requests cannot deadlock: the user row, then device
rows or an admin's credentials, then sessions and shifts, and the audit chain last.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import Refusal
from app.models import Tenant, User
from app.services.audit import append_event
from app.settings import get_settings

INVALID_CREDENTIALS = Refusal(401, "invalid_credentials")
ACCOUNT_LOCKED = Refusal(401, "account_locked")
DEVICE_REVOKED = Refusal(401, "device_revoked")
SESSION_ENDED = Refusal(401, "session_ended")


@dataclass(frozen=True)
class Actor:
    """Who did it, for the audit trail. The command-line tool acts as SYSTEM."""

    type: str
    id: uuid.UUID | None


SYSTEM = Actor("system", None)


def lock_guard(
    session: Session, *, user_id: uuid.UUID | None = None, user_code: str | None = None
) -> User | None:
    """Load a guard and hold the row until the transaction ends.

    The lock makes attempt counters, session rotation and shifts safe under parallel requests.
    """
    query = select(User).where(User.role == "guard").with_for_update()
    query = query.where(User.id == user_id if user_code is None else User.user_code == user_code)
    return session.scalars(query).one_or_none()


def find_guard(session: Session, user_id: uuid.UUID) -> User | None:
    """Load a guard without locking the row, for requests that only read."""
    return session.scalars(
        select(User).where(User.role == "guard", User.id == user_id)
    ).one_or_none()


def tenant_is_active(session: Session, tenant_id: uuid.UUID) -> bool:
    status = session.scalar(select(Tenant.status).where(Tenant.id == tenant_id))
    return status == "active"


def is_locked(user: User, now: datetime) -> bool:
    """Say whether the account is locked; a lock that has run out is cleared."""
    if user.locked_until is None:
        return False
    if user.locked_until > now:
        return True
    clear_failures(user)
    return False


def count_failure(user: User, now: datetime) -> bool:
    """Count one wrong PIN, password or code. True if this one locked the account."""
    settings = get_settings()
    user.failed_attempts += 1
    if user.failed_attempts < settings.pin_max_attempts:
        return False
    user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
    return True


def clear_failures(user: User) -> None:
    user.failed_attempts = 0
    user.locked_until = None


def audit(
    session: Session,
    user: User,
    action: str,
    *,
    actor: Actor | None = None,
    entity: tuple[str, uuid.UUID] | None = None,
    **payload: Any,
) -> None:
    """Append one event about a user. Call it last: it holds the tenant's audit lock.

    The roles guard and admin are also the names of the actor types.
    """
    session.flush()
    actor = actor or Actor(user.role, user.id)
    entity_type, entity_id = entity or ("user", user.id)
    append_event(
        session,
        tenant_id=user.tenant_id,
        actor_type=actor.type,
        actor_id=actor.id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        site_id=user.site_id,
        payload=payload,
    )
