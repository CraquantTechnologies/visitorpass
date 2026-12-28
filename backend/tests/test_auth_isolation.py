"""Row-level security, grants and the tenant-code function for the sign-in tables."""

import uuid

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.db import resolve_tenant_code, tenant_session
from app.services import provisioning
from app.services.guards import SYSTEM
from tests.helpers import TenantRef, World, add_guard

TABLES = (
    "gates",
    "users",
    "guard_devices",
    "shifts",
    "backup_codes",
    "otp_challenges",
    "sessions",
)


@pytest.fixture
def filled(world: World) -> World:
    """The world tenant with at least one row in every sign-in table."""
    provisioning.issue_backup_code(world.app_engine, world.tenant_id, world.guard.user_id, SYSTEM)
    tokens = world.sign_in()
    started = world.post(
        "/shifts/start", {"gate_id": str(world.gate_id)}, token=tokens["access_token"]
    )
    assert started.status_code == 200
    return world


@pytest.mark.parametrize("table", TABLES)
def test_other_tenant_and_no_tenant_see_nothing(
    filled: World, tenant_b: TenantRef, table: str
) -> None:
    count = f"SELECT count(*) FROM {table}"  # noqa: S608
    assert filled.rows(count)[0][0] >= 1
    with tenant_session(tenant_b.tenant_id, engine=filled.app_engine) as session:
        assert session.execute(text(count)).scalar_one() == 0
    with filled.app_engine.connect() as conn:
        assert conn.execute(text(count)).scalar_one() == 0


@pytest.mark.parametrize("table", TABLES)
def test_rls_is_forced_and_delete_is_denied(filled: World, table: str) -> None:
    flags = filled.rows(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = :t", t=table
    )
    assert tuple(flags[0]) == (True, True)
    with pytest.raises(ProgrammingError, match="permission denied"):
        filled.rows(f"DELETE FROM {table} RETURNING id")  # noqa: S608
    with pytest.raises(ProgrammingError, match="permission denied"):
        filled.rows(f"UPDATE {table} SET tenant_id = tenant_id RETURNING id")  # noqa: S608


@pytest.mark.parametrize("table", ("guard_devices", "shifts", "backup_codes", "otp_challenges"))
def test_cannot_insert_for_another_tenant(filled: World, tenant_b: TenantRef, table: str) -> None:
    """Copy the tenant's own row, changing only the id and the tenant."""
    columns = [
        r.column_name
        for r in filled.rows(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = :t AND column_name NOT IN ('id', 'tenant_id')",
            t=table,
        )
    ]
    names = ", ".join(columns)
    with pytest.raises(ProgrammingError, match="row-level security"):
        filled.rows(
            f"INSERT INTO {table} (tenant_id, {names}) "  # noqa: S608
            f"SELECT :b, {names} FROM {table} LIMIT 1 RETURNING id",
            b=tenant_b.tenant_id,
        )


def test_app_role_cannot_create_gates_or_change_a_role_or_user_code(world: World) -> None:
    for sql in (
        "INSERT INTO gates (tenant_id, site_id, name) VALUES (:t, :s, 'x') RETURNING id",
        "UPDATE users SET role = 'admin' WHERE site_id = :s AND tenant_id = :t RETURNING id",
        "UPDATE users SET user_code = 'x-1' WHERE site_id = :s AND tenant_id = :t RETURNING id",
    ):
        with pytest.raises(ProgrammingError, match="permission denied"):
            world.rows(sql, t=world.tenant_id, s=world.site_id)


CHANGES = ("name = 'New'", "mobile = '+919999999999'", "site_id = site_id", "status = 'disabled'")


@pytest.mark.parametrize("change", CHANGES)
def test_app_role_changes_a_guard_but_never_an_admin(world: World, change: str) -> None:
    sql = f"UPDATE users SET {change} WHERE id = :id RETURNING id"  # noqa: S608
    assert len(world.rows(sql, id=world.guard.user_id)) == 1
    with pytest.raises(ProgrammingError, match="only the owner role may change an admin"):
        world.rows(sql, id=world.admin_id)


def test_app_role_cannot_create_an_admin(world: World) -> None:
    columns = "id, tenant_id, role, user_code, name"
    with pytest.raises(ProgrammingError, match="row-level security"):
        with tenant_session(world.tenant_id, engine=world.app_engine) as session:
            session.execute(
                text(
                    f"INSERT INTO users ({columns}) "  # noqa: S608
                    "VALUES (gen_random_uuid(), :t, 'admin', 'intruder', 'x')"
                ),
                {"t": world.tenant_id},
            )


def test_references_cannot_cross_tenants(world: World, tenant_b: TenantRef) -> None:
    with pytest.raises(IntegrityError, match="gates_site_fkey"):
        provisioning.create_gate(
            world.owner_engine, world.tenant_id, site_id=tenant_b.site_id, name="x"
        )
    with pytest.raises(IntegrityError, match="users_site_fkey"):
        add_guard(world.owner_engine, world.tenant_id, tenant_b.site_id)
    foreign_gate = provisioning.create_gate(
        world.owner_engine, tenant_b.tenant_id, site_id=tenant_b.site_id, name="b"
    )
    with pytest.raises(IntegrityError, match="shifts_gate_fkey"):
        world.rows(
            "INSERT INTO shifts (tenant_id, user_id, gate_id, started_at) "
            "VALUES (:t, :u, :g, now()) RETURNING id",
            t=world.tenant_id,
            u=world.guard.user_id,
            g=foreign_gate,
        )


def test_tenant_code_function(world: World) -> None:
    assert resolve_tenant_code(world.tenant_code, engine=world.app_engine) == world.tenant_id
    assert resolve_tenant_code("no-such-code", engine=world.app_engine) is None
    assert resolve_tenant_code("", engine=world.app_engine) is None

    world.as_owner("UPDATE tenants SET status = 'suspended' WHERE id = :t", t=world.tenant_id)
    assert resolve_tenant_code(world.tenant_code, engine=world.app_engine) is None


def test_tenant_code_function_is_locked_down(app_engine: Engine, owner_engine: Engine) -> None:
    with owner_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT prosecdef, proconfig, has_function_privilege('visitorpass_app', oid, "
                "'EXECUTE') AS app, EXISTS (SELECT FROM aclexplode(proacl) WHERE grantee = 0) "
                "AS public FROM pg_proc WHERE proname = 'tenant_id_for_code'"
            )
        ).one()
    assert row.prosecdef is True
    assert row.proconfig == ["search_path=pg_catalog, pg_temp"]
    assert (row.app, row.public) == (True, False)


def test_owner_lookup_policy_does_not_open_tenants_to_the_app_role(
    world: World, tenant_b: TenantRef
) -> None:
    assert [r.id for r in world.rows("SELECT id FROM tenants")] == [world.tenant_id]
    with world.app_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM tenants")).scalar_one() == 0


@pytest.mark.parametrize("code", ["ab", "A-CODE", "under_score", "x" * 21])
def test_tenant_code_format(owner_engine: Engine, code: str) -> None:
    with pytest.raises(IntegrityError, match="tenants_code_check"):
        provisioning.create_tenant(owner_engine, code=code, name=str(uuid.uuid4()))
