"""The people visitors come to see: added with app.cli, picked by the guard at check-in.

The app role can only read hosts, so adding and changing them works only as the owner role.
"""

import re
import unicodedata
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field

from sqlalchemy import Engine, Select, func, or_, select, tuple_, update
from sqlalchemy.orm import Session

from app.db import tenant_session
from app.errors import Refusal
from app.mobile import normalise_mobile
from app.models import ApprovalLink, Host
from app.security import AccessClaims, utcnow
from app.services.audit import append_event
from app.services.guards import SESSION_ENDED, SYSTEM, find_guard
from app.services.tenant_settings import load_settings

# Namespace for pg_advisory_xact_lock.
_HOST_LOCK = 0x484F5354  # "HOST"
_MAX_TEXT = 100


@dataclass(frozen=True)
class HostInfo:
    """What a guard may see. Never the mobile or the email."""

    id: uuid.UUID
    name: str = field(repr=False)
    department: str | None


@dataclass(frozen=True)
class HostPage:
    hosts: list[HostInfo]
    next_cursor: uuid.UUID | None


@dataclass(frozen=True)
class AdminHostInfo(HostInfo):
    """What the admin's host filter shows."""

    active: bool


@dataclass(frozen=True)
class AdminHostPage:
    hosts: list[AdminHostInfo]
    next_cursor: uuid.UUID | None


@dataclass(frozen=True)
class HostChanges:
    """New values as typed; None leaves a field alone. An empty email or department clears it."""

    name: str | None = field(default=None, repr=False)
    mobile: str | None = field(default=None, repr=False)
    email: str | None = field(default=None, repr=False)
    department: str | None = None
    active: bool | None = None
    site_id: uuid.UUID | None = None
    # Every site of the client, instead of one.
    all_sites: bool = False


def lock_host(session: Session, tenant_id: uuid.UUID, host_id: uuid.UUID) -> None:
    """Make sending links to a host and changing the host run one by one.

    The app role may not lock the row itself. Take it before any approval row.
    """
    key = func.hashtext(f"{tenant_id}:{host_id}")
    session.execute(select(func.pg_advisory_xact_lock(_HOST_LOCK, key)))


def _text(value: str, what: str) -> str:
    text = value.strip()
    if not 1 <= len(text) <= _MAX_TEXT or any(unicodedata.category(c) == "Cc" for c in text):
        raise ValueError(f"the {what} must be 1 to {_MAX_TEXT} characters on one line")
    return text


def _department(value: str) -> str | None:
    return _text(value, "department") if value.strip() else None


def _email(value: str) -> str | None:
    email = value.strip()
    if not email:
        return None
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ValueError("not an email address")
    return email


def create_host(
    engine: Engine,
    tenant_id: uuid.UUID,
    *,
    name: str,
    mobile: str,
    email: str | None = None,
    department: str | None = None,
    site_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """Add a host. Without a site they are at every site of the client. Raises ValueError."""
    host_id = uuid.uuid4()
    with tenant_session(tenant_id, engine=engine) as session:
        codes = load_settings(session, tenant_id).allowed_country_codes
        session.add(
            Host(
                id=host_id,
                tenant_id=tenant_id,
                name=_text(name, "name"),
                mobile=normalise_mobile(mobile, codes),
                email=_email(email or ""),
                department=_department(department or ""),
                site_id=site_id,
            )
        )
        session.flush()
        _audit(session, tenant_id, host_id, site_id, "host.created")
    return host_id


def update_host(
    engine: Engine, tenant_id: uuid.UUID, host_id: uuid.UUID, changes: HostChanges
) -> list[str] | None:
    """Change a host and return the changed fields, or None if there is no such host.

    A host who is disabled or gets another mobile must not answer through a link already sent,
    so those links stop working.
    """
    with tenant_session(tenant_id, engine=engine) as session:
        lock_host(session, tenant_id, host_id)
        host = session.get(Host, host_id, with_for_update=True)
        if host is None:
            return None
        new: dict[str, object] = {}
        if changes.name is not None:
            new["name"] = _text(changes.name, "name")
        if changes.mobile is not None:
            codes = load_settings(session, tenant_id).allowed_country_codes
            new["mobile"] = normalise_mobile(changes.mobile, codes)
        if changes.email is not None:
            new["email"] = _email(changes.email)
        if changes.department is not None:
            new["department"] = _department(changes.department)
        if changes.active is not None:
            new["active"] = changes.active
        if changes.all_sites or changes.site_id is not None:
            new["site_id"] = None if changes.all_sites else changes.site_id

        old = {name: getattr(host, name) for name in new}
        changed = [name for name in new if new[name] != old[name]]
        for name in changed:
            setattr(host, name, new[name])
        session.flush()
        if "mobile" in changed or ("active" in changed and not host.active):
            session.execute(
                update(ApprovalLink)
                .where(
                    ApprovalLink.host_id == host_id,
                    ApprovalLink.replaced_at.is_(None),
                    ApprovalLink.used_at.is_(None),
                )
                .values(replaced_at=utcnow())
            )
        for name in changed:
            # Names, mobiles and emails never go into the audit trail, only that they changed.
            payload: dict[str, object] = {"field": "site" if name == "site_id" else name}
            if name == "active":
                payload |= {"old_value": old[name], "new_value": new[name]}
            elif name == "site_id":
                sites = {"old_site_id": old[name], "new_site_id": new[name]}
                payload |= {key: site for key, site in sites.items() if site is not None}
            action = "host.disabled" if name == "active" and not host.active else "host.updated"
            _audit(session, tenant_id, host_id, host.site_id, action, payload)
        return changed


def _audit(
    session: Session,
    tenant_id: uuid.UUID,
    host_id: uuid.UUID,
    site_id: uuid.UUID | None,
    action: str,
    payload: dict[str, object] | None = None,
) -> None:
    append_event(
        session,
        tenant_id=tenant_id,
        actor_type=SYSTEM.type,
        actor_id=SYSTEM.id,
        action=action,
        entity_type="host",
        entity_id=host_id,
        site_id=site_id,
        payload=payload,
    )


def all_hosts(engine: Engine, tenant_id: uuid.UUID) -> list[Host]:
    """Every host of a client, for app.cli only."""
    with tenant_session(tenant_id, engine=engine) as session:
        hosts = list(session.scalars(select(Host).order_by(func.lower(Host.name), Host.id)))
        session.expunge_all()
        return hosts


def find_host(session: Session, host_id: uuid.UUID, site_id: uuid.UUID | None) -> Host | None:
    """An active host who can be visited at this site."""
    return session.scalars(
        select(Host).where(
            Host.id == host_id,
            Host.active,
            or_(Host.site_id.is_(None), Host.site_id == site_id),
        )
    ).one_or_none()


def list_hosts(
    engine: Engine,
    claims: AccessClaims,
    *,
    search: str | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> HostPage | Refusal:
    """The active hosts of the guard's site, by name."""
    with tenant_session(claims.tenant_id, engine=engine) as session:
        user = find_guard(session, claims.user_id)
        if user is None:
            return SESSION_ENDED
        query = select(Host).where(
            Host.active, or_(Host.site_id.is_(None), Host.site_id == user.site_id)
        )
        found, next_cursor = _by_name(session, query, search, cursor, limit)
        return HostPage([HostInfo(h.id, h.name, h.department) for h in found], next_cursor)


def _by_name(
    session: Session,
    query: Select[Host],
    search: str | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> tuple[Sequence[Host], uuid.UUID | None]:
    """One page of a host query, and the cursor of the next one."""
    by_name = func.lower(Host.name)
    if search:
        query = query.where(Host.name.icontains(search, autoescape=True))
    if cursor is not None:
        # The last host of the previous page.
        last = select(by_name).where(Host.id == cursor).scalar_subquery()
        query = query.where(tuple_(by_name, Host.id) > tuple_(last, cursor))
    found = session.scalars(query.order_by(by_name, Host.id).limit(limit + 1)).all()
    return found[:limit], found[limit - 1].id if len(found) > limit else None


def search_all_hosts(
    engine: Engine,
    tenant_id: uuid.UUID,
    *,
    search: str | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> AdminHostPage:
    """Every host of the client, by name, also those no longer active: old visits name them."""
    with tenant_session(tenant_id, engine=engine) as session:
        found, next_cursor = _by_name(session, select(Host), search, cursor, limit)
        hosts = [AdminHostInfo(h.id, h.name, h.department, h.active) for h in found]
        return AdminHostPage(hosts, next_cursor)
