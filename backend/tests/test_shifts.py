"""Shifts, and the audit chain over a whole working day."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy.exc import IntegrityError

from app.db import tenant_session
from app.services import provisioning
from app.services.audit import verify_chain
from tests.helpers import World, wrong


def _start(world: World, token: str, gate_id: uuid.UUID) -> tuple[int, str]:
    response = world.post("/shifts/start", {"gate_id": str(gate_id)}, token=token)
    body = response.json()
    return response.status_code, str(body.get("code") or body["id"])


def test_start_and_end(world: World) -> None:
    token = world.sign_in()["access_token"]
    status, shift_id = _start(world, token, world.gate_id)
    assert status == 200
    # A retry gets the same shift; another gate is refused.
    assert _start(world, token, world.gate_id) == (200, shift_id)
    assert _start(world, token, world.other_gate_id) == (409, "shift_already_open")
    assert world.actions().count("shift.started") == 1

    ended = world.post("/shifts/end", token=token)
    assert (ended.status_code, ended.json()["ended_how"]) == (200, "guard")
    event = world.last_event()
    assert event.action == "shift.ended"
    assert event.payload == {"gate_id": str(world.gate_id), "ended_how": "guard"}
    assert world.post("/shifts/end", token=token).json()["code"] == "no_open_shift"
    assert _start(world, token, world.other_gate_id)[0] == 200


def test_parallel_starts_open_one_shift(world: World) -> None:
    token = world.sign_in()["access_token"]
    gates = [world.gate_id, world.other_gate_id] * 3
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda gate: _start(world, token, gate)[0], gates))
    assert sorted(set(results)) == [200, 409]
    assert world.rows("SELECT count(*) FROM shifts")[0][0] == 1


def test_database_allows_one_open_shift_per_guard(world: World) -> None:
    insert = (
        "INSERT INTO shifts (tenant_id, user_id, gate_id, started_at) "
        "VALUES (:t, :u, :g, now()) RETURNING id"
    )
    params = {"t": world.tenant_id, "u": world.guard.user_id, "g": world.gate_id}
    world.rows(insert, **params)
    with pytest.raises(IntegrityError, match="shifts_one_open_per_guard"):
        world.rows(insert, **params)


def test_gate_must_be_active_and_at_the_guards_site(world: World) -> None:
    token = world.sign_in()["access_token"]
    site = provisioning.create_site(world.owner_engine, world.tenant_id, name="Other plant")
    gate = provisioning.create_gate(world.owner_engine, world.tenant_id, site_id=site, name="x")
    assert _start(world, token, gate) == (404, "gate_not_found")
    assert _start(world, token, uuid.uuid4()) == (404, "gate_not_found")
    world.as_owner("UPDATE gates SET status = 'inactive' WHERE id = :g", g=world.gate_id)
    assert _start(world, token, world.gate_id) == (404, "gate_not_found")


def test_sign_in_closes_a_shift_left_open(world: World) -> None:
    _start(world, world.sign_in()["access_token"], world.gate_id)
    # The PIN alone does not touch the shift.
    world.pending()
    assert world.rows("SELECT ended_how FROM shifts")[0].ended_how is None
    world.sign_in()
    assert world.rows("SELECT ended_how FROM shifts")[0].ended_how == "expired"
    assert world.actions()[-3:] == ["otp.verified", "shift.ended", "auth.login"]


def test_logout_closes_the_shift_but_only_its_own(world: World) -> None:
    old = world.sign_in()["access_token"]
    new = world.sign_in(device=uuid.uuid4())["access_token"]
    _start(world, new, world.gate_id)
    world.post("/auth/logout", token=old)
    assert world.rows("SELECT ended_how FROM shifts")[0].ended_how is None
    world.post("/auth/logout", token=new)
    assert world.rows("SELECT ended_how FROM shifts")[0].ended_how == "logout"


def test_chain_is_clean_after_a_full_day(world: World) -> None:
    world.login(pin=wrong(world.guard.pin))
    pending = world.pending()
    world.verify(pending, otp=wrong(world.sms.last_code))
    tokens = world.verify(pending, otp=world.sms.last_code).json()
    _start(world, tokens["access_token"], world.gate_id)
    tokens = world.refresh(tokens["refresh_token"]).json()
    world.post("/auth/logout", token=tokens["access_token"])

    with tenant_session(world.tenant_id, engine=world.app_engine) as session:
        assert verify_chain(session, world.tenant_id) is None
    assert world.actions() == [
        "tenant.created",
        "site.created",
        "gate.created",
        "gate.created",
        "user.created",
        "user.created",
        "auth.login_failed",
        "otp.sent",
        "otp.failed",
        "otp.verified",
        "auth.login",
        "shift.started",
        "shift.ended",
        "auth.logout",
    ]
