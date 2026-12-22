"""Shared test helpers."""

import uuid
from dataclasses import dataclass

from sqlalchemy import Engine, text

from app.db import tenant_session


@dataclass(frozen=True)
class TenantRef:
    tenant_id: uuid.UUID
    site_id: uuid.UUID


def create_tenant(owner_engine: Engine, name: str) -> TenantRef:
    """Provision a tenant and one site as the owner role.

    Row-level security is forced, so the owner sets the new tenant's id as the session
    tenant before inserting, like any other writer.
    """
    with owner_engine.connect() as conn:
        tenant_id = conn.execute(text("SELECT gen_random_uuid()")).scalar_one()
    with tenant_session(tenant_id, engine=owner_engine) as session:
        session.execute(
            text("INSERT INTO tenants (id, name) VALUES (:id, :name)"),
            {"id": tenant_id, "name": name},
        )
        site_id = session.execute(
            text("INSERT INTO sites (tenant_id, name) VALUES (:t, :name) RETURNING id"),
            {"t": tenant_id, "name": f"{name} main gate"},
        ).scalar_one()
    return TenantRef(tenant_id=tenant_id, site_id=site_id)
