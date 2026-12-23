"""Creating tenants, sites, gates and users, and issuing temporary PINs and backup codes.

Shared by app.cli (owner role, actor system) and the admin endpoints (app role, actor admin).
The app role has no INSERT on tenants, gates or users, so creating those works only as owner.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.db import tenant_session
from app.errors import Refusal
from app.models import BackupCode, Gate, Site, Tenant, User
from app.security import backup_code_digest, hash_pin, new_backup_code, new_pin, utcnow
from app.services.audit import append_event
from app.services.guards import SYSTEM, Actor, audit, clear_failures, lock_guard
from app.services.sessions import revoke_user_sessions
from app.settings import get_settings

USER_NOT_FOUND = Refusal(404, "user_not_found")


def normalise_mobile(value: str) -> str:
    """Return an Indian mobile as +91 and ten digits, or raise ValueError."""
    digits = re.sub(r"[\s-]", "", value)
    match = re.fullmatch(r"(?:\+91|91|0)?([6-9][0-9]{9})", digits)
    if match is None:
        raise ValueError("not an Indian mobile number")
    return f"+91{match.group(1)}"


def _audit_created(
    session: Session,
    tenant_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    site_id: uuid.UUID | None = None,
) -> None:
    append_event(
        session,
        tenant_id=tenant_id,
        actor_type=SYSTEM.type,
        actor_id=SYSTEM.id,
        action=f"{entity_type}.created",
        entity_type=entity_type,
        entity_id=entity_id,
        site_id=site_id,
    )


def create_tenant(engine: Engine, *, code: str, name: str) -> uuid.UUID:
    tenant_id = uuid.uuid4()
    with tenant_session(tenant_id, engine=engine) as session:
        session.add(Tenant(id=tenant_id, code=code, name=name))
        session.flush()
        _audit_created(session, tenant_id, "tenant", tenant_id)
    return tenant_id


def create_site(engine: Engine, tenant_id: uuid.UUID, *, name: str) -> uuid.UUID:
    site_id = uuid.uuid4()
    with tenant_session(tenant_id, engine=engine) as session:
        session.add(Site(id=site_id, tenant_id=tenant_id, name=name))
        session.flush()
        _audit_created(session, tenant_id, "site", site_id, site_id)
    return site_id


def create_gate(
    engine: Engine, tenant_id: uuid.UUID, *, site_id: uuid.UUID, name: str
) -> uuid.UUID:
    gate_id = uuid.uuid4()
    with tenant_session(tenant_id, engine=engine) as session:
        session.add(Gate(id=gate_id, tenant_id=tenant_id, site_id=site_id, name=name))
        session.flush()
        _audit_created(session, tenant_id, "gate", gate_id, site_id)
    return gate_id


@dataclass(frozen=True)
class NewUser:
    id: uuid.UUID
    # Shown once and never stored. Admins sign in with a password (later slice), so None.
    temporary_pin: str | None = field(repr=False)


def create_user(
    engine: Engine,
    tenant_id: uuid.UUID,
    *,
    role: str,
    user_code: str,
    name: str,
    site_id: uuid.UUID | None,
    mobile: str | None,
) -> NewUser:
    user_id = uuid.uuid4()
    pin = new_pin() if role == "guard" else None
    with tenant_session(tenant_id, engine=engine) as session:
        session.add(
            User(
                id=user_id,
                tenant_id=tenant_id,
                site_id=site_id,
                role=role,
                user_code=user_code,
                name=name,
                mobile=normalise_mobile(mobile) if mobile else None,
                pin_hash=hash_pin(pin) if pin else None,
                must_change_pin=pin is not None,
            )
        )
        session.flush()
        _audit_created(session, tenant_id, "user", user_id, site_id)
    return NewUser(id=user_id, temporary_pin=pin)


def find_guard_id(engine: Engine, tenant_id: uuid.UUID, user_code: str) -> uuid.UUID | None:
    with tenant_session(tenant_id, engine=engine) as session:
        return session.scalar(
            select(User.id).where(User.role == "guard", User.user_code == user_code)
        )


def reset_pin(
    engine: Engine, tenant_id: uuid.UUID, user_id: uuid.UUID, actor: Actor
) -> str | Refusal:
    """Give a guard a temporary PIN, clear the lockout and end the guard's sessions."""
    now = utcnow()
    with tenant_session(tenant_id, engine=engine) as session:
        user = lock_guard(session, user_id=user_id)
        if user is None:
            return USER_NOT_FOUND
        pin = new_pin()
        user.pin_hash = hash_pin(pin)
        user.must_change_pin = True
        clear_failures(user)
        revoke_user_sessions(session, user.id, now)
        audit(session, user, "auth.pin_reset", actor=actor)
        return pin


def issue_backup_code(
    engine: Engine, tenant_id: uuid.UUID, user_id: uuid.UUID, actor: Actor
) -> str | Refusal:
    """Give a guard a one-time code to use in place of the OTP. It cancels any earlier one."""
    now = utcnow()
    with tenant_session(tenant_id, engine=engine) as session:
        user = lock_guard(session, user_id=user_id)
        if user is None:
            return USER_NOT_FOUND
        session.execute(
            update(BackupCode)
            .where(
                BackupCode.user_id == user.id,
                BackupCode.used_at.is_(None),
                BackupCode.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        code = new_backup_code()
        row = BackupCode(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            user_id=user.id,
            code_hash=backup_code_digest(tenant_id, user.id, code),
            issued_by=actor.id,
            expires_at=now + timedelta(minutes=get_settings().backup_code_ttl_minutes),
        )
        session.add(row)
        audit(
            session,
            user,
            "auth.backup_code_issued",
            actor=actor,
            entity=("backup_code", row.id),
            user_id=user.id,
        )
        return code
