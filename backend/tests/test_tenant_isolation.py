"""Row-level security, checked as the restricted app role (docs/decisions/0004 and 0006)."""

import uuid

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import ProgrammingError

from app.db import tenant_session
from app.services.audit import AuditError, append_event
from tests.helpers import TenantRef

TABLES = ("tenants", "sites", "audit_events")


def _append(app_engine: Engine, tenant: TenantRef) -> None:
    with tenant_session(tenant.tenant_id, engine=app_engine) as session:
        append_event(
            session,
            tenant_id=tenant.tenant_id,
            actor_type="system",
            actor_id=None,
            action="test.event",
            entity_type="site",
            entity_id=tenant.site_id,
            site_id=tenant.site_id,
        )


def test_app_role_is_restricted(app_engine: Engine) -> None:
    with app_engine.connect() as conn:
        role = conn.execute(
            text(
                "SELECT rolname, rolsuper, rolbypassrls, rolcreatedb, rolcreaterole "
                "FROM pg_roles WHERE rolname = current_user"
            )
        ).one()
        owned = conn.execute(
            text("SELECT count(*) FROM pg_tables WHERE tableowner = current_user")
        ).scalar_one()
        rls_active = [
            conn.execute(text("SELECT row_security_active(:t)"), {"t": t}).scalar_one()
            for t in TABLES
        ]

    assert role.rolname == "visitorpass_app"
    assert role.rolsuper is False
    assert role.rolbypassrls is False
    assert role.rolcreatedb is False
    assert role.rolcreaterole is False
    assert owned == 0
    assert rls_active == [True, True, True]


def test_rls_is_enabled_and_forced(owner_engine: Engine) -> None:
    with owner_engine.connect() as conn:
        flags = conn.execute(
            text(
                "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE relname IN ('tenants', 'sites', 'audit_events') ORDER BY relname"
            )
        ).all()
    assert [tuple(f) for f in flags] == [
        ("audit_events", True, True),
        ("sites", True, True),
        ("tenants", True, True),
    ]


@pytest.mark.parametrize("setting", [None, ""])
def test_no_tenant_set_returns_zero_rows(
    app_engine: Engine, tenant_a: TenantRef, setting: str | None
) -> None:
    _append(app_engine, tenant_a)
    with app_engine.begin() as conn:
        if setting is not None:
            conn.execute(text("SELECT set_config('app.tenant_id', :v, true)"), {"v": setting})
        counts = [conn.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() for t in TABLES]  # noqa: S608
    assert counts == [0, 0, 0]


def test_tenant_reads_only_its_own_rows(
    app_engine: Engine, tenant_a: TenantRef, tenant_b: TenantRef
) -> None:
    _append(app_engine, tenant_a)
    _append(app_engine, tenant_b)

    with tenant_session(tenant_a.tenant_id, engine=app_engine) as session:
        tenant_ids = session.execute(text("SELECT id FROM tenants")).scalars().all()
        site_tenants = session.execute(text("SELECT DISTINCT tenant_id FROM sites")).scalars()
        audit_tenants = session.execute(
            text("SELECT DISTINCT tenant_id FROM audit_events")
        ).scalars()
        b_rows = [
            session.execute(
                text(f"SELECT count(*) FROM {t} WHERE {c} = :b"),  # noqa: S608
                {"b": tenant_b.tenant_id},
            ).scalar_one()
            for t, c in (("tenants", "id"), ("sites", "tenant_id"), ("audit_events", "tenant_id"))
        ]
        assert tenant_ids == [tenant_a.tenant_id]
        assert list(site_tenants) == [tenant_a.tenant_id]
        assert list(audit_tenants) == [tenant_a.tenant_id]
        assert b_rows == [0, 0, 0]


def test_tenant_cannot_insert_rows_for_another_tenant(
    app_engine: Engine, tenant_a: TenantRef, tenant_b: TenantRef
) -> None:
    with (
        pytest.raises(ProgrammingError, match="row-level security"),
        tenant_session(tenant_a.tenant_id, engine=app_engine) as session,
    ):
        session.execute(
            text("INSERT INTO sites (tenant_id, name) VALUES (:b, 'intruder')"),
            {"b": tenant_b.tenant_id},
        )

    with (
        pytest.raises(ProgrammingError, match="row-level security"),
        tenant_session(tenant_a.tenant_id, engine=app_engine) as session,
    ):
        session.execute(
            text(
                "INSERT INTO audit_events (tenant_id, seq, occurred_at, actor_type, action, "
                "entity_type, prev_hash, hash) VALUES (:b, 999, now(), 'system', 'x.y', 'site', "
                "decode(repeat('00', 32), 'hex'), decode(repeat('00', 32), 'hex'))"
            ),
            {"b": tenant_b.tenant_id},
        )

    # Creating tenants is for the owner role only.
    with (
        pytest.raises(ProgrammingError, match="permission denied"),
        tenant_session(tenant_a.tenant_id, engine=app_engine) as session,
    ):
        session.execute(
            text("INSERT INTO tenants (id, name) VALUES (:b, 'intruder')"),
            {"b": tenant_b.tenant_id},
        )


def test_append_event_refuses_another_tenant(
    app_engine: Engine, tenant_a: TenantRef, tenant_b: TenantRef
) -> None:
    with (
        pytest.raises(AuditError, match="does not match"),
        tenant_session(tenant_a.tenant_id, engine=app_engine) as session,
    ):
        append_event(
            session,
            tenant_id=tenant_b.tenant_id,
            actor_type="system",
            actor_id=None,
            action="test.event",
            entity_type="site",
            entity_id=None,
        )


def test_audit_event_cannot_reference_another_tenants_site(
    app_engine: Engine, tenant_a: TenantRef, tenant_b: TenantRef
) -> None:
    with (
        pytest.raises(Exception, match="audit_events_site_fkey"),
        tenant_session(tenant_a.tenant_id, engine=app_engine) as session,
    ):
        append_event(
            session,
            tenant_id=tenant_a.tenant_id,
            actor_type="system",
            actor_id=None,
            action="test.event",
            entity_type="site",
            entity_id=None,
            site_id=tenant_b.site_id,
        )


def test_tenant_cannot_update_rows_of_another_tenant(
    app_engine: Engine, owner_engine: Engine, tenant_a: TenantRef, tenant_b: TenantRef
) -> None:
    _append(app_engine, tenant_b)

    with tenant_session(tenant_a.tenant_id, engine=app_engine) as session:
        other = session.execute(
            text("UPDATE sites SET name = 'hijacked' WHERE id = :b"), {"b": tenant_b.site_id}
        )
        own = session.execute(
            text("UPDATE sites SET status = 'inactive' WHERE id = :a"), {"a": tenant_a.site_id}
        )
        assert other.rowcount == 0  # type: ignore[attr-defined]
        assert own.rowcount == 1  # type: ignore[attr-defined]

    denied = [
        ("UPDATE sites SET tenant_id = :b WHERE id = :a", "permission denied"),
        ("UPDATE tenants SET name = 'hijacked' WHERE id = :b", "permission denied"),
        ("UPDATE audit_events SET action = 'x.y' WHERE tenant_id = :b", "permission denied"),
    ]
    for sql, message in denied:
        with (
            pytest.raises(ProgrammingError, match=message),
            tenant_session(tenant_a.tenant_id, engine=app_engine) as session,
        ):
            session.execute(text(sql), {"a": tenant_a.site_id, "b": tenant_b.tenant_id})

    with tenant_session(tenant_b.tenant_id, engine=owner_engine) as session:
        name = session.execute(
            text("SELECT name FROM sites WHERE id = :b"), {"b": tenant_b.site_id}
        ).scalar_one()
    assert name == "Tenant B main gate"


def test_app_role_cannot_delete_sites(app_engine: Engine, tenant_a: TenantRef) -> None:
    with (
        pytest.raises(ProgrammingError, match="permission denied"),
        tenant_session(tenant_a.tenant_id, engine=app_engine) as session,
    ):
        session.execute(text("DELETE FROM sites WHERE id = :a"), {"a": tenant_a.site_id})


def test_setting_does_not_outlive_the_transaction(app_engine: Engine, tenant_a: TenantRef) -> None:
    # One pooled connection, so the second checkout reuses the one the session used.
    engine = create_engine(app_engine.url, pool_size=1, max_overflow=0)
    try:
        with tenant_session(tenant_a.tenant_id, engine=engine):
            pass
        with engine.connect() as conn:
            value = conn.execute(text("SELECT current_setting('app.tenant_id', true)")).scalar()
            sites = conn.execute(text("SELECT count(*) FROM sites")).scalar_one()
    finally:
        engine.dispose()
    assert value in (None, "")
    assert sites == 0


def test_tenant_session_requires_a_uuid(app_engine: Engine) -> None:
    with pytest.raises(TypeError), tenant_session(str(uuid.uuid4()), engine=app_engine):  # type: ignore[arg-type]
        pass
