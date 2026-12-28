"""Row-level security, grants and cross-tenant references for the visitor entry tables."""

import uuid

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.db import tenant_session
from app.security import AccessClaims, decode_token, new_access_token
from app.services import provisioning
from tests.entry import Entry, outcome
from tests.helpers import TenantRef, World, add_guard

TABLES = ("hosts", "visitors", "photo_uploads", "visits", "idempotency_keys")
# The columns the app role may change; everything else is refused.
UPDATABLE = {
    "hosts": {"name", "mobile", "email", "department", "active", "site_id"},
    "visitors": {"company", "last_visit_at"},
    "photo_uploads": {"used_at"},
    "visits": {
        *("status", "otp_status_out", "otp_out_verified_at", "otp_out_override_reason"),
        *("otp_out_override_note", "photo_out_path", "check_out_at", "check_out_by"),
        *("check_out_gate_id", "check_out_shift_id", "check_out_method", "force_out_reason"),
        "force_out_note",
    },
    "idempotency_keys": set(),
}
# The only columns it may fill on a new host. The other tables take every column.
HOST_INSERT = {"id", "tenant_id", "name", "mobile", "email", "department", "site_id"}


@pytest.fixture
def filled(entry: Entry) -> Entry:
    """The entry tenant with at least one row in every new table."""
    entry.world.as_owner(
        "INSERT INTO hosts (tenant_id, name) VALUES (:t, 'Asha')", t=entry.world.tenant_id
    )
    assert entry.visit().status_code == 201
    return entry


def _granted(world: World, table: str, right: str) -> set[str]:
    return {
        column
        for column in _columns(world, table)
        if world.rows(
            "SELECT has_column_privilege('visitorpass_app', :t, :c, :r)", t=table, c=column, r=right
        )[0][0]
    }


def _columns(world: World, table: str) -> list[str]:
    rows = world.rows(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = :t",
        t=table,
    )
    return [r.column_name for r in rows]


@pytest.mark.parametrize("table", TABLES)
def test_other_tenant_and_no_tenant_see_nothing(
    filled: Entry, tenant_b: TenantRef, table: str
) -> None:
    count = f"SELECT count(*) FROM {table}"  # noqa: S608
    engine = filled.world.app_engine
    assert filled.world.rows(count)[0][0] >= 1
    with tenant_session(tenant_b.tenant_id, engine=engine) as session:
        assert session.execute(text(count)).scalar_one() == 0
    with engine.connect() as conn:
        assert conn.execute(text(count)).scalar_one() == 0


@pytest.mark.parametrize("table", TABLES)
def test_rls_is_forced_and_grants_are_narrow(filled: Entry, table: str) -> None:
    world = filled.world
    flags = world.rows(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = :t", t=table
    )
    assert tuple(flags[0]) == (True, True)
    with pytest.raises(ProgrammingError, match="permission denied"):
        world.rows(f"DELETE FROM {table} RETURNING id")  # noqa: S608
    assert _granted(world, table, "UPDATE") == UPDATABLE[table]
    may_insert = HOST_INSERT if table == "hosts" else set(_columns(world, table))
    assert _granted(world, table, "INSERT") == may_insert


@pytest.mark.parametrize("table", TABLES)
def test_cannot_insert_for_another_tenant(filled: Entry, tenant_b: TenantRef, table: str) -> None:
    granted = _granted(filled.world, table, "INSERT")
    columns = [c for c in _columns(filled.world, table) if c in granted - {"id", "tenant_id"}]
    names = ", ".join(columns)
    with pytest.raises(ProgrammingError, match="row-level security"):
        filled.world.rows(
            f"INSERT INTO {table} (tenant_id, {names}) "  # noqa: S608
            f"SELECT :b, {names} FROM {table} LIMIT 1 RETURNING id",
            b=tenant_b.tenant_id,
        )


def test_app_role_writes_only_the_granted_host_columns(world: World) -> None:
    host_id = world.rows(
        "INSERT INTO hosts (id, tenant_id, name, mobile, email, department, site_id) VALUES "
        "(gen_random_uuid(), :t, 'Asha', '+919812345678', 'a@example.com', 'Stores', NULL) "
        "RETURNING id",
        t=world.tenant_id,
    )[0].id
    world.rows(
        "UPDATE hosts SET name = 'Bina', mobile = '+919812345679', email = NULL, "
        "department = NULL, active = false, site_id = :s WHERE id = :id RETURNING id",
        s=world.site_id,
        id=host_id,
    )
    before = world.rows("SELECT * FROM hosts")
    row = before[0]
    assert (row.name, row.mobile) == ("Bina", "+919812345679")
    assert (row.email, row.department) == (None, None)
    assert (row.active, row.site_id) == (False, world.site_id)

    for sql in (
        "INSERT INTO hosts (tenant_id, name, active) VALUES (:t, 'x', true) RETURNING id",
        "INSERT INTO hosts (tenant_id, name, created_at) VALUES (:t, 'x', now()) RETURNING id",
        "UPDATE hosts SET id = gen_random_uuid() WHERE tenant_id = :t RETURNING id",
        "UPDATE hosts SET tenant_id = tenant_id WHERE tenant_id = :t RETURNING id",
        "UPDATE hosts SET created_at = now() WHERE tenant_id = :t RETURNING id",
        "DELETE FROM hosts WHERE tenant_id = :t RETURNING id",
    ):
        with pytest.raises(ProgrammingError, match="permission denied"):
            world.rows(sql, t=world.tenant_id)
    assert world.rows("SELECT * FROM hosts") == before


def test_app_role_cannot_write_another_clients_hosts(world: World, tenant_b: TenantRef) -> None:
    theirs = "SELECT id, tenant_id, name, active FROM hosts"
    with tenant_session(tenant_b.tenant_id, engine=world.owner_engine) as session:
        session.execute(
            text("INSERT INTO hosts (tenant_id, name) VALUES (:b, 'Theirs')"),
            {"b": tenant_b.tenant_id},
        )
        before = session.execute(text(theirs)).all()
    with pytest.raises(ProgrammingError, match="row-level security"):
        world.rows(
            "INSERT INTO hosts (tenant_id, name) VALUES (:b, 'x') RETURNING id",
            b=tenant_b.tenant_id,
        )
    changed = world.rows(
        "UPDATE hosts SET name = 'Taken', active = false WHERE id = :id RETURNING id",
        id=before[0].id,
    )
    assert changed == []
    # Without a client nothing at all can be written.
    with pytest.raises(ProgrammingError, match="row-level security"):
        with world.app_engine.begin() as conn:
            conn.execute(
                text("INSERT INTO hosts (tenant_id, name) VALUES (:t, 'x')"),
                {"t": world.tenant_id},
            )
    with tenant_session(tenant_b.tenant_id, engine=world.owner_engine) as session:
        assert session.execute(text(theirs)).all() == before


def test_the_host_policies_of_the_app_role_check_the_client(world: World) -> None:
    rows = world.rows(
        "SELECT policyname, permissive, cmd, roles::text AS roles, qual, with_check "
        "FROM pg_policies WHERE tablename = 'hosts' ORDER BY policyname"
    )
    assert [(r.policyname, r.permissive, r.cmd, r.roles) for r in rows] == [
        ("hosts_app_insert", "RESTRICTIVE", "INSERT", "{visitorpass_app}"),
        ("hosts_app_update", "RESTRICTIVE", "UPDATE", "{visitorpass_app}"),
        ("hosts_tenant_isolation", "PERMISSIVE", "ALL", "{public}"),
    ]
    rule = rows[2].with_check
    assert "app.tenant_id" in rule
    assert [(r.qual, r.with_check) for r in rows] == [(None, rule), (rule, rule), (rule, rule)]


def test_every_reference_starts_with_the_tenant(entry: Entry) -> None:
    rows = entry.world.rows(
        "SELECT conrelid::regclass::text AS t, conname, pg_get_constraintdef(oid) AS definition "
        "FROM pg_constraint WHERE contype = 'f' AND conrelid::regclass::text = ANY(:tables)",
        tables=list(TABLES),
    )
    assert len(rows) >= 13
    for row in rows:
        assert row.definition.startswith(
            ("FOREIGN KEY (tenant_id, ", "FOREIGN KEY (tenant_id) REFERENCES tenants(id)")
        ), row.conname


@pytest.fixture
def foreign(entry: Entry, owner_engine: Engine, tenant_b: TenantRef) -> Entry:
    """A signed-in guard of another client, with an open shift and the same visitor mobile."""
    world, b = entry.world, tenant_b.tenant_id
    gate_id = provisioning.create_gate(owner_engine, b, site_id=tenant_b.site_id, name="B gate")
    guard = add_guard(owner_engine, b, tenant_b.site_id)
    with tenant_session(b, engine=owner_engine) as session:
        code = session.execute(
            text("SELECT code FROM tenants WHERE id = :b"), {"b": b}
        ).scalar_one()
    signed_in = world.login(guard, tenant_code=code, device=uuid.uuid4()).json()
    tokens = world.verify(signed_in["pending_token"], otp=world.sms.last_code).json()
    other = Entry(world, tokens["access_token"], mobile=entry.mobile)
    started = world.post("/shifts/start", {"gate_id": str(gate_id)}, other.token)
    assert started.status_code == 200
    return other


def test_another_tenants_photo_token_profile_and_otp_are_refused(
    entry: Entry, foreign: Entry
) -> None:
    world = entry.world
    assert outcome(foreign.visit(photo_token=entry.photo())) == (409, "photo_invalid")
    visitor_id = entry.visit().json()["visitor_id"]
    assert foreign.lookup().json() == {"visitors": []}
    assert outcome(foreign.visit(visitor_id=visitor_id)) == (404, "visitor_not_found")
    world.as_owner("INSERT INTO hosts (tenant_id, name) VALUES (:t, 'Asha')", t=world.tenant_id)
    host_id = str(world.rows("SELECT id FROM hosts")[0].id)
    assert outcome(foreign.visit(host_id=host_id)) == (404, "host_not_found")

    world.set("otp_at_check_in", "true")
    # The other tenant's token, for the very same mobile.
    assert outcome(entry.visit(otp_token=foreign.otp_token())) == (403, "otp_token_invalid")


def test_another_tenants_visits_cannot_be_seen_or_closed(entry: Entry, foreign: Entry) -> None:
    mine, theirs = entry.visit().json()["id"], foreign.visit().json()["id"]
    assert [v["visit_id"] for v in foreign.find_open().json()["visits"]] == [theirs]
    assert [v["visit_id"] for v in entry.find_open().json()["visits"]] == [mine]
    listed = entry.world.get("/visits/on-site", foreign.token).json()
    assert [v["visit_id"] for v in listed["visits"]] == [theirs]
    for response in (
        foreign.check_out(mine),
        foreign.force_out(mine),
        entry.world.get(f"/visits/{mine}/photo", foreign.token),
    ):
        assert outcome(response) == (404, "visit_not_found")
    # Both are still inside, each at their own client.
    assert entry.check_out(mine).status_code == 200
    assert foreign.check_out(theirs).status_code == 200


def test_the_policy_of_one_tenant_does_not_touch_another(entry: Entry, foreign: Entry) -> None:
    entry.world.set("otp_at_check_in", "true")
    assert foreign.visit().json()["otp_status_in"] == "not_required"
    assert outcome(entry.visit()) == (403, "otp_required")


def test_a_guard_id_from_another_tenant_gets_nothing(entry: Entry, tenant_b: TenantRef) -> None:
    # With the guard's live session, so that only the other tenant is wrong.
    claims = decode_token(AccessClaims, entry.token)
    assert claims is not None and claims.family_id is not None
    assert entry.lookup().status_code == 200
    entry.token = new_access_token(claims.model_copy(update={"tenant_id": tenant_b.tenant_id}))
    assert outcome(entry.lookup()) == (401, "session_ended")
    assert outcome(entry.upload()) == (401, "session_ended")


def test_a_visit_cannot_reference_another_tenants_row(filled: Entry, foreign: Entry) -> None:
    theirs = foreign.visit().json()
    # Closed, so that the copies do not break the rule of one open visit first.
    filled.everyone_leaves()
    columns = [c for c in _columns(filled.world, "visits") if c not in ("id", "photo_path")]
    theirs |= {"check_out_gate_id": theirs["gate_id"], "check_out_shift_id": theirs["shift_id"]}
    exits = ("check_out_gate_id", "check_out_shift_id")
    for column in ("visitor_id", "site_id", "gate_id", "shift_id", *exits):
        picked = ", ".join(":theirs" if c == column else c for c in columns)
        with pytest.raises(IntegrityError, match=f"visits_{column.removesuffix('_id')}_fkey"):
            filled.world.rows(
                f"INSERT INTO visits ({', '.join(columns)}, photo_path) "  # noqa: S608
                f"SELECT {picked}, 'x' FROM visits LIMIT 1 RETURNING id",
                theirs=uuid.UUID(theirs[column]),
            )
