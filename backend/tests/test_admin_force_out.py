"""An admin closes a visit that nobody checked out: rules, races, and what everyone sees after."""

import csv
import io
import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import Row

from app.db import tenant_session
from app.security import utcnow
from app.services import provisioning
from app.services.audit import verify_chain
from tests.approval import Approval
from tests.entry import Entry, outcome
from tests.helpers import TenantRef, World, open_admin_session
from tests.register import Register, visit_of
from tests.test_admin_guards import _in_turn

NOTE = "Went home by the back gate"
REASONS = ["left_unseen", "otp_not_possible", "duplicate_entry", "other"]
CLOSED = (409, "visit_not_open")
ADMIN_ROW = "SELECT id FROM users WHERE id = :id FOR UPDATE"
VISIT_ROW = "SELECT id FROM visits WHERE id = :id FOR UPDATE"


@dataclass
class Closer:
    """An admin who forces visitors out."""

    world: World
    token: str | None

    def force_out(self, visit_id: object, key: str | None = None, **changes: Any) -> httpx.Response:
        body = {"reason_code": "left_unseen", "note": NOTE} | changes
        headers = {"Idempotency-Key": key or str(uuid.uuid4())}
        return self.world.post(f"/admin/visits/{visit_id}/force-out", body, self.token, headers)


@pytest.fixture
def admin(world: World) -> Closer:
    return Closer(world, world.admin_token())


@pytest.fixture
def register(world: World) -> Register:
    return Register.begin(world)


@pytest.fixture
def inside(entry: Entry) -> str:
    return visit_of(entry)


def _row(world: World, visit_id: str) -> Row[Any]:
    return world.rows("SELECT * FROM visits WHERE id = :id", id=uuid.UUID(visit_id))[0]


def _closings(world: World) -> list[Row[Any]]:
    return world.rows(
        "SELECT * FROM audit_events WHERE action IN ('visit.force_out', 'visit.checked_out')"
    )


def _on_site(entry: Entry) -> dict[str, Any]:
    response = entry.world.get("/visits/on-site", entry.token)
    assert response.status_code == 200, response.text
    return dict(response.json())


# closing


@pytest.mark.parametrize("reason", REASONS)
def test_every_reason_closes_the_visit(admin: Closer, inside: str, reason: str) -> None:
    world, start = admin.world, utcnow()
    # The OTP of the client does not matter: the visitor is not there.
    world.set("otp_at_check_out", "true")
    response = admin.force_out(inside, reason_code=reason, note=f"  {NOTE} ")
    assert response.status_code == 200, response.text
    visit = _row(world, inside)
    assert response.json() == {
        "id": inside,
        "status": "checked_out",
        "check_out_at": visit.check_out_at.isoformat().replace("+00:00", "Z"),
        "check_out_gate_id": None,
        "check_out_shift_id": None,
        "check_out_method": "force_out",
        "otp_status_out": None,
    }
    assert (visit.status, visit.check_out_method, visit.check_out_by) == (
        *("checked_out", "force_out", world.admin_id),
    )
    assert (visit.force_out_reason, visit.force_out_note) == (reason, NOTE)
    assert (visit.check_out_gate_id, visit.check_out_shift_id) == (None, None)
    assert start <= visit.check_out_at <= utcnow()
    # What was written at the entry stays.
    assert (visit.gate_id, visit.visitor_name) == (world.gate_id, "Meera Nair")


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"note": None}, "note_required"),
        ({"note": ""}, "note_required"),
        ({"note": "   "}, "note_required"),
        ({"note": " \n\t "}, "note_required"),
        ({"note": "x" * 501}, "validation_error"),
        ({"note": "a\x00b"}, "validation_error"),
        ({"note": 5}, "validation_error"),
        ({"reason_code": "in_a_hurry"}, "validation_error"),
        ({"reason_code": None}, "validation_error"),
    ],
)
def test_it_needs_a_known_reason_and_a_note(
    admin: Closer, inside: str, changes: dict[str, Any], code: str
) -> None:
    assert outcome(admin.force_out(inside, **changes)) == (422, code)
    assert _row(admin.world, inside).status == "checked_in"
    assert _closings(admin.world) == []


def test_the_note_can_be_left_out_of_no_request(admin: Closer, inside: str) -> None:
    path, headers = f"/admin/visits/{inside}/force-out", {"Idempotency-Key": str(uuid.uuid4())}
    response = admin.world.post(path, {"reason_code": "other"}, admin.token, headers)
    assert outcome(response) == (422, "note_required")
    assert admin.force_out(inside, note="x" * 500).status_code == 200


def test_a_closed_visit_stays_as_it_was_closed(admin: Closer, entry: Entry, inside: str) -> None:
    assert entry.check_out(inside).status_code == 200
    before = _row(admin.world, inside)
    assert outcome(admin.force_out(inside)) == CLOSED
    assert _row(admin.world, inside) == before

    forced = visit_of(entry)
    assert admin.force_out(forced).status_code == 200
    assert outcome(admin.force_out(forced, note="Again")) == CLOSED
    assert _row(admin.world, forced).force_out_note == NOTE
    assert outcome(entry.force_out(forced)) == CLOSED
    assert outcome(entry.check_out(forced)) == CLOSED
    assert len(_closings(admin.world)) == 2


# who, and where


def test_another_clients_visit_is_unknown(admin: Closer, inside: str, tenant_b: TenantRef) -> None:
    world = admin.world
    user = provisioning.create_user(
        world.owner_engine,
        tenant_b.tenant_id,
        role="admin",
        user_code="other",
        name="Other Admin",
        site_id=None,
        mobile=None,
    )
    stranger = Closer(world, open_admin_session(world.app_engine, tenant_b.tenant_id, user.id))
    assert outcome(stranger.force_out(inside)) == (404, "visit_not_found")
    assert outcome(admin.force_out(uuid.uuid4())) == (404, "visit_not_found")
    assert outcome(admin.force_out("nonsense")) == (422, "validation_error")
    assert _row(world, inside).status == "checked_in"


def test_only_an_admin_with_an_open_session(admin: Closer, entry: Entry, inside: str) -> None:
    world = admin.world
    assert world.post("/admin/auth/logout", token=admin.token).status_code == 204
    for token, refusal in (
        (None, (401, "not_authenticated")),
        (entry.token, (403, "forbidden")),
        (admin.token, (401, "session_ended")),
    ):
        assert outcome(Closer(world, token).force_out(inside)) == refusal
    assert _row(world, inside).status == "checked_in"


@pytest.mark.parametrize("status", ["active", "inactive"])
def test_any_site_of_the_client_even_switched_off(
    admin: Closer, entry: Entry, inside: str, status: str
) -> None:
    world = admin.world
    far = Entry.at_another_site(world)
    there = visit_of(far)
    site_id = _row(world, there).site_id
    assert site_id != world.site_id
    # Nobody is at the gate any more.
    assert world.post("/shifts/end", token=far.token).status_code == 200
    world.as_owner("UPDATE sites SET status = :s WHERE id = :id", s=status, id=site_id)
    # A guard of the other site cannot.
    assert outcome(entry.force_out(there)) == (404, "visit_not_found")
    assert admin.force_out(there).status_code == 200
    assert _row(world, there).status == "checked_out"
    assert world.last_event().site_id == site_id
    assert _row(world, inside).status == "checked_in"


# the same request again


def test_a_repeat_gets_the_first_reply(admin: Closer, inside: str) -> None:
    key = str(uuid.uuid4())
    first = admin.force_out(inside, key)
    again = admin.force_out(inside, key)
    assert (first.status_code, again.status_code) == (200, 200)
    assert again.json() == first.json()
    assert len(_closings(admin.world)) == 1
    # Ids, codes and times only.
    [kept] = admin.world.rows("SELECT * FROM idempotency_keys WHERE key = :k", k=key)
    assert kept.user_id == admin.world.admin_id
    assert kept.response == first.json()
    assert NOTE not in str(kept)


def test_a_key_belongs_to_one_request(admin: Closer, entry: Entry, inside: str) -> None:
    key, other = str(uuid.uuid4()), visit_of(entry)
    assert admin.force_out(inside, key).status_code == 200
    reused = (409, "idempotency_key_reused")
    assert outcome(admin.force_out(inside, key, note="Another note")) == reused
    assert outcome(admin.force_out(inside, key, reason_code="other")) == reused
    assert outcome(admin.force_out(other, key)) == reused
    assert _row(admin.world, other).status == "checked_in"


def test_an_old_key_is_refused(admin: Closer, inside: str) -> None:
    key = str(uuid.uuid4())
    assert admin.force_out(inside, key).status_code == 200
    admin.world.as_owner(
        "UPDATE idempotency_keys SET expires_at = now() - interval '1 second' WHERE key = :k", k=key
    )
    assert outcome(admin.force_out(inside, key)) == (409, "idempotency_key_expired")


def test_a_refused_request_can_be_corrected_with_the_same_key(admin: Closer, inside: str) -> None:
    key = str(uuid.uuid4())
    assert outcome(admin.force_out(inside, key, note=" ")) == (422, "note_required")
    assert admin.force_out(inside, key).status_code == 200


@pytest.mark.parametrize("key", [None, "short"])
def test_a_key_is_needed(admin: Closer, inside: str, key: str | None) -> None:
    headers = {"Idempotency-Key": key} if key else {}
    body = {"reason_code": "other", "note": NOTE}
    path = f"/admin/visits/{inside}/force-out"
    response = admin.world.post(path, body, admin.token, headers)
    assert outcome(response) == (422, "validation_error")
    assert _row(admin.world, inside).status == "checked_in"


@pytest.mark.parametrize("same_key", [True, False])
def test_two_presses_at_the_same_moment(admin: Closer, inside: str, same_key: bool) -> None:
    """They wait for the admin's own row, one after the other."""
    keys = [str(uuid.uuid4())] * 2 if same_key else [str(uuid.uuid4()), str(uuid.uuid4())]
    first, second = _in_turn(
        admin.world,
        ADMIN_ROW,
        admin.world.admin_id,
        lambda: admin.force_out(inside, keys[0]),
        lambda: admin.force_out(inside, keys[1]),
    )
    assert first.status_code == 200, first.text
    if same_key:
        assert (second.status_code, second.json()) == (200, first.json())
    else:
        assert outcome(second) == CLOSED
    assert len(_closings(admin.world)) == 1


@pytest.mark.parametrize("admin_first", [True, False])
@pytest.mark.parametrize("way", ["check_out", "force_out"])
def test_an_admin_and_a_guard_at_the_same_moment(
    admin: Closer, entry: Entry, inside: str, way: str, admin_first: bool
) -> None:
    world = admin.world

    def guard() -> httpx.Response:
        return entry.check_out(inside) if way == "check_out" else entry.force_out(inside)

    def by_admin() -> httpx.Response:
        return admin.force_out(inside)

    jobs = [by_admin, guard] if admin_first else [guard, by_admin]
    won, lost = _in_turn(world, VISIT_ROW, uuid.UUID(inside), *jobs)
    assert won.status_code == 200, won.text
    assert outcome(lost) == CLOSED
    visit = _row(world, inside)
    assert visit.check_out_by == (world.admin_id if admin_first else world.guard.user_id)
    assert (visit.check_out_shift_id is None) == admin_first
    [event] = _closings(world)
    assert event.actor_type == ("admin" if admin_first else "guard")
    with tenant_session(world.tenant_id, engine=world.app_engine) as session:
        assert verify_chain(session, world.tenant_id) is None


# what everyone sees afterwards


def test_the_lists_and_the_dashboard(
    admin: Closer, entry: Entry, register: Register, inside: str
) -> None:
    still = visit_of(entry)
    # Left open since yesterday: it counts on the day it is closed.
    register.came_at(inside, utcnow() - timedelta(days=1))
    before = register.dashboard()
    assert (before["inside_now"], before["forced_outs_today"]) == (2, 0)
    assert _on_site(entry)["total"] == 2

    assert admin.force_out(inside).status_code == 200
    after = register.dashboard()
    assert (after["inside_now"], after["forced_outs_today"]) == (1, 1)
    assert after["check_outs_today"] == 0
    on_site = _on_site(entry)
    assert (on_site["total"], [v["visit_id"] for v in on_site["visits"]]) == (1, [still])
    assert register.ids(status="inside") == [still]
    assert register.ids(status="forced_out") == [inside]


def test_who_closed_it_in_the_list_the_detail_and_the_csv(
    admin: Closer, entry: Entry, register: Register, inside: str
) -> None:
    by_guard, left, still = (visit_of(entry) for _ in range(3))
    assert admin.force_out(inside, reason_code="other").status_code == 200
    assert entry.force_out(by_guard).status_code == 200
    assert entry.check_out(left, mobile=_mobile(register, left)).status_code == 200

    # visit: status, closed by an admin, the guard, the admin
    expected = {
        inside: ("forced_out", True, None, "Test Admin"),
        by_guard: ("forced_out", False, "Test Guard", None),
        left: ("left", False, "Test Guard", None),
        still: ("inside", False, None, None),
    }
    lines = {line["visit_id"]: line for line in register.lines()}
    rows = {row["Visit ID"]: row for row in register.table()}
    assert set(lines) == set(rows) == set(expected)
    for visit_id, (status, by_admin, exit_guard, closing_admin) in expected.items():
        line, detail, row = lines[visit_id], register.detail(visit_id), rows[visit_id]
        assert (line["status"], line["closed_by_admin"]) == (status, by_admin)
        # The name of the admin and the reason are for the detail and the CSV.
        assert not {"closing_admin", "force_out_reason", "force_out_note"} & set(line)
        assert (detail["status"], detail["closed_by_admin"]) == (status, by_admin)
        assert (detail["exit_guard"], detail["closing_admin"]) == (exit_guard, closing_admin)
        assert (row["Exit guard"], row["Closed by admin"]) == (
            *(exit_guard or "", closing_admin or ""),
        )

    detail, row = register.detail(inside), rows[inside]
    assert (detail["force_out_reason"], detail["force_out_note"]) == ("other", NOTE)
    assert (detail["exit_gate_name"], detail["otp_exit"]) == (None, None)
    assert (row["Force-out reason"], row["Force-out note"]) == ("other", NOTE)
    assert (row["Exit gate"], row["Minutes inside"]) == ("", "")
    [closing] = [e for e in detail["timeline"] if e["action"] == "visit.force_out"]
    assert (closing["actor_type"], closing["actor_name"]) == ("admin", "Test Admin")


def _mobile(register: Register, visit_id: str) -> str:
    return str(register.detail(visit_id)["mobile"])


def test_the_new_column_is_the_last_one(register: Register, inside: str) -> None:
    text = register.export().content.decode("utf-8-sig")
    header = next(csv.reader(io.StringIO(text, newline="")))
    assert header[-4:] == ["Entry guard", "Exit guard", "ID type", "Closed by admin"]


def test_the_host_and_the_waiting_list(admin: Closer, entry: Entry, register: Register) -> None:
    approval = Approval.begin(entry)
    visit_id = approval.ask()
    assert approval.listed() == [visit_id]
    assert register.dashboard()["pending_approvals"] == 1
    assert admin.force_out(visit_id).status_code == 200

    assert outcome(approval.view()) == CLOSED
    assert outcome(approval.decide()) == CLOSED
    assert outcome(approval.resend(visit_id)) == CLOSED
    assert approval.listed() == []
    assert register.dashboard()["pending_approvals"] == 0
    # The request itself runs out by itself, as after a guard's force-out.
    assert register.detail(visit_id)["approval_state"] == "pending"
    approval.overdue()
    assert register.detail(visit_id)["approval_state"] == "expired"


def test_the_visitor_can_come_in_again(admin: Closer, entry: Entry, inside: str) -> None:
    assert outcome(entry.visit()) == (409, "already_checked_in")
    assert admin.force_out(inside).status_code == 200
    again = entry.visit()
    assert again.status_code == 201, again.text
    assert again.json()["id"] != inside


# the audit trail and the logs


def test_one_audit_event_and_nothing_personal(
    admin: Closer,
    entry: Entry,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
) -> None:
    caplog.set_level(logging.DEBUG)
    world = admin.world
    visit_id = visit_of(entry, visitor_name="Zebunnisa Khan")
    before = len(world.actions())
    note = "Quagga seen leaving"
    replies = [
        admin.force_out(visit_id, note=note),
        admin.force_out(visit_id, note=note),
        admin.force_out(visit_id, note=note * 50),
    ]
    assert [r.status_code for r in replies] == [200, 409, 422]
    events = world.rows("SELECT * FROM audit_events ORDER BY seq")[before:]
    assert [e.action for e in events] == ["visit.force_out"]
    [event] = events
    assert (event.actor_type, event.actor_id) == ("admin", world.admin_id)
    assert (event.entity_type, str(event.entity_id), event.site_id) == (
        *("visit", visit_id, world.site_id),
    )
    # The whole payload: no note, name or mobile, and no gate or shift.
    assert event.payload == {
        "status_from": "checked_in",
        "status_to": "checked_out",
        "check_out_method": "force_out",
        "reason_code": "left_unseen",
    }

    printed = capfd.readouterr()
    output = caplog.text + printed.out + printed.err
    # The requests themselves were logged, so the checks below look at something.
    assert f"/admin/visits/{visit_id}/force-out" in output
    for secret in ("Quagga", "Zebunnisa", entry.mobile, entry.mobile.removeprefix("+91")):
        assert secret not in output
        assert secret not in "".join(r.text for r in replies)
