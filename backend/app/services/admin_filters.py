"""What the admin's filters offer. Inactive ones too, because old visits name them."""

import uuid
from dataclasses import dataclass, field

from sqlalchemy import Engine, func, select

from app.db import tenant_session
from app.models import Gate, Site, User
from app.settings import get_settings


@dataclass(frozen=True)
class SiteChoice:
    id: uuid.UUID
    name: str
    active: bool


@dataclass(frozen=True)
class GateChoice(SiteChoice):
    site_id: uuid.UUID


@dataclass(frozen=True)
class UserChoice:
    id: uuid.UUID
    name: str = field(repr=False)
    role: str
    active: bool


@dataclass(frozen=True)
class Choices:
    sites: list[SiteChoice]
    gates: list[GateChoice]
    users: list[UserChoice]
    # The clock of the admin screens (app.india_time).
    utc_offset_minutes: int


def choices(engine: Engine, tenant_id: uuid.UUID) -> Choices:
    with tenant_session(tenant_id, engine=engine) as session:
        sites = session.scalars(select(Site).order_by(func.lower(Site.name), Site.id))
        gates = session.scalars(select(Gate).order_by(func.lower(Gate.name), Gate.id))
        users = session.scalars(select(User).order_by(func.lower(User.name), User.id))
        return Choices(
            sites=[SiteChoice(s.id, s.name, s.status == "active") for s in sites],
            gates=[GateChoice(g.id, g.name, g.status == "active", g.site_id) for g in gates],
            users=[UserChoice(u.id, u.name, u.role, u.status == "active") for u in users],
            utc_offset_minutes=get_settings().display_utc_offset_minutes,
        )
