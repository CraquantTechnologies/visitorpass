"""The admin's guards and devices: list, look at, add, change, move and switch off.

Also that an old access token of a guard is worth nothing once their session is over.
"""

import logging
import re
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from sqlalchemy import Row, text

from app.db import tenant_session
from app.main import API_PREFIX, app
from app.services import provisioning
from app.services.audit import verify_chain
from tests.approval import Approval
from tests.entry import JPEG, NOTE, Entry, new_mobile, outcome
from tests.helpers import GuardRef, TenantRef, World, add_guard, bearer, open_admin_session, wrong
from tests.test_route_roles import OPEN

TYPED = "98123 45678"
MOBILE = "+919812345678"  # TYPED, as it is stored
OTHER = "+919812345679"
FOREIGN = "+971501234567"


@dataclass
class GuardAdmin:
    world: World
    token: str | None

    def post(self, path: str, body: Any = None) -> httpx.Response:
        return self.world.post(f"/admin/users{path}", body, self.token)

    def search(self, **body: Any) -> httpx.Response:
        return self.post("/search", body)

    def codes(self, **body: Any) -> list[str]:
        response = self.search(**body)
        assert response.status_code == 200, response.text
        return [guard["user_code"] for guard in response.json()["guards"]]

    def view(self, user_id: object) -> httpx.Response:
        return self.world.get(f"/admin/users/{user_id}", self.token)

    def seen(self, user_id: object) -> dict[str, Any]:
        response = self.view(user_id)
        assert response.status_code == 200, response.text
        return dict(response.json())

    def create(self, **changes: Any) -> httpx.Response:
        body = {
            "user_code": "ravi",
            "name": "Ravi Kumar",
            "mobile": TYPED,
            "site_id": str(self.world.site_id),
        }
        return self.post("", body | changes)

    def add(self, user_code: str = "ravi", mobile: str = MOBILE, **changes: Any) -> GuardRef:
        response = self.create(user_code=user_code, mobile=mobile, **changes)
        assert response.status_code == 201, response.text
        reply = response.json()
        return GuardRef(uuid.UUID(reply["id"]), user_code, reply["temporary_pin"], mobile)

    def change(self, user_id: object, **body: Any) -> httpx.Response:
        return self.world.patch(f"/admin/users/{user_id}", body, self.token)

    def changed(self, user_id: object, **body: Any) -> list[str]:
        response = self.change(user_id, **body)
        assert response.status_code == 200, response.text
        return list(response.json()["changed"])

    def disable(self, user_id: object, **body: Any) -> httpx.Response:
        return self.post(f"/{user_id}/disable", body or None)

    def enable(self, user_id: object) -> httpx.Response:
        return self.post(f"/{user_id}/enable")

    def switch_off(self, user_id: object) -> None:
        response = self.disable(user_id, confirm_last_guard=True)
        assert response.status_code == 204, response.text

    def devices(self, **query: Any) -> list[dict[str, Any]]:
        params = "&".join(f"{name}={value}" for name, value in query.items())
        response = self.world.get(f"/admin/devices?{params}", self.token)
        assert response.status_code == 200, response.text
        return list(response.json()["items"])

    def block(self, device_id: object) -> None:
        response = self.world.post(f"/admin/devices/{device_id}/revoke", None, self.token)
        assert response.status_code == 204, response.text

    def row(self, user_id: object) -> Row[Any]:
        return self.world.rows("SELECT * FROM users WHERE id = :id", id=uuid.UUID(str(user_id)))[0]

    def events(self, start: int = 0) -> list[Row[Any]]:
        return self.world.rows("SELECT * FROM audit_events ORDER BY seq")[start:]


@pytest.fixture
def admin(world: World) -> GuardAdmin:
    return GuardAdmin(world, world.admin_token())


@pytest.fixture
def colleague(world: World) -> GuardRef:
    """A second active guard, so that the first is not the last one of the site."""
    return world.add_guard()


@pytest.fixture
def stranger(world: World, tenant_b: TenantRef) -> GuardAdmin:
    """The admin of another client."""
    user = provisioning.create_user(
        *(world.owner_engine, tenant_b.tenant_id),
        role="admin",
        user_code="admin",
        name="Other Admin",
        site_id=None,
        mobile=None,
    )
    return GuardAdmin(world, open_admin_session(world.app_engine, tenant_b.tenant_id, user.id))


def _site(world: World, name: str = "Second plant") -> str:
    return str(provisioning.create_site(world.owner_engine, world.tenant_id, name=name))


def _close_site(world: World, site_id: str) -> None:
    world.as_owner("UPDATE sites SET status = 'inactive' WHERE id = :id", id=uuid.UUID(site_id))


def _state(world: World) -> tuple[Any, ...]:
    """Everything a refused request could have written."""
    return (
        world.rows("SELECT id, name, mobile, site_id, status FROM users ORDER BY id"),
        world.rows("SELECT id, ended_how FROM shifts ORDER BY id"),
        world.rows("SELECT id, status FROM visits ORDER BY id"),
        world.rows("SELECT id, revoked_at FROM sessions ORDER BY id"),
        world.rows("SELECT id, revoked_at FROM backup_codes ORDER BY id"),
        world.rows("SELECT count(*) FROM photo_uploads"),
        world.actions(),
    )


def _live_sessions(world: World, user_id: uuid.UUID) -> int:
    return int(
        world.rows(
            "SELECT count(*) FROM sessions WHERE user_id = :u AND revoked_at IS NULL", u=user_id
        )[0][0]
    )


def _shifts(world: World, user_id: uuid.UUID) -> list[str | None]:
    rows = world.rows(
        "SELECT ended_how FROM shifts WHERE user_id = :u ORDER BY started_at", u=user_id
    )
    return [r.ended_how for r in rows]


# Who may use these endpoints


def test_every_endpoint_needs_an_admin(world: World) -> None:
    """tests/test_route_roles.py walks the whole API; this names what belongs to this slice."""
    paths = app.openapi()["paths"]
    found = {
        (method.upper(), path.removeprefix(API_PREFIX))
        for path, methods in paths.items()
        for method in methods
        if path.startswith((f"{API_PREFIX}/admin/users", f"{API_PREFIX}/admin/devices"))
    }
    assert found == {
        ("POST", "/admin/users/search"),
        ("POST", "/admin/users"),
        ("GET", "/admin/users/{user_id}"),
        ("PATCH", "/admin/users/{user_id}"),
        ("POST", "/admin/users/{user_id}/disable"),
        ("POST", "/admin/users/{user_id}/enable"),
        ("POST", "/admin/users/{user_id}/reset-pin"),
        ("POST", "/admin/users/{user_id}/backup-code"),
        ("GET", "/admin/devices"),
        ("POST", "/admin/devices/{device_id}/revoke"),
    }
    guard, before = world.sign_in()["access_token"], _state(world)
    for method, path in found:
        url = API_PREFIX + re.sub(r"\{\w+\}", str(world.guard.user_id), path)
        assert world.client.request(method, url).status_code == 401, path
        response = world.client.request(method, url, headers=bearer(guard))
        assert outcome(response) == (403, "forbidden"), path
    assert _state(world) == before


def test_an_admins_id_is_not_found(admin: GuardAdmin) -> None:
    world, before = admin.world, _state(admin.world)
    for user_id in (world.admin_id, uuid.uuid4()):
        for response in (
            admin.view(user_id),
            admin.change(user_id, name="Taken"),
            admin.change(user_id, site_id=str(world.site_id), confirm_last_guard=True),
            admin.disable(user_id, confirm_last_guard=True),
            admin.enable(user_id),
            admin.post(f"/{user_id}/reset-pin"),
            admin.post(f"/{user_id}/backup-code"),
        ):
            assert outcome(response) == (404, "user_not_found")
    assert admin.codes() == [world.guard.user_code]
    assert _state(world) == before


def test_another_clients_admin_finds_and_changes_nothing(
    admin: GuardAdmin, stranger: GuardAdmin, tenant_b: TenantRef
) -> None:
    world = admin.world
    theirs = add_guard(world.owner_engine, tenant_b.tenant_id, tenant_b.site_id)
    world.sign_in()
    device_id = admin.devices()[0]["id"]
    before, user_id = _state(world), world.guard.user_id
    for response in (
        stranger.view(user_id),
        stranger.change(user_id, name="Taken"),
        stranger.disable(user_id, confirm_last_guard=True),
        stranger.enable(user_id),
    ):
        assert outcome(response) == (404, "user_not_found")
    revoke = world.post(f"/admin/devices/{device_id}/revoke", None, stranger.token)
    assert outcome(revoke) == (404, "device_not_found")
    assert stranger.codes() == stranger.codes(search="") == [theirs.user_code]
    assert stranger.codes(site_id=str(world.site_id)) == []
    assert stranger.devices() == stranger.devices(user_id=user_id) == []
    # A cursor of another client leads nowhere.
    assert stranger.codes(cursor=str(user_id)) == []
    assert _state(world) == before
    # The same code and mobile are free for another client.
    assert (
        stranger.create(
            user_code=world.guard.user_code,
            mobile=world.guard.mobile,
            site_id=str(tenant_b.site_id),
        ).status_code
        == 201
    )


# The list and one guard


def test_the_list_filters_and_pages(admin: GuardAdmin) -> None:
    world, far = admin.world, _site(admin.world)
    admin.add("bina", new_mobile(), name="Bina Shah")
    admin.add("asha", new_mobile(), name="asha Rao", site_id=far)
    off = admin.add("chitra", new_mobile(), name="Chitra 100%")
    admin.switch_off(off.user_id)
    everyone = ["asha", "bina", "chitra", world.guard.user_code]  # "Test Guard" is the last
    assert admin.codes() == everyone
    assert admin.codes(search=" SHA ") == ["asha", "bina"]
    assert admin.codes(search="bin") == ["bina"]
    assert admin.codes(search=world.guard.user_code.upper()) == [world.guard.user_code]
    assert admin.codes(search="100%") == ["chitra"]
    assert admin.codes(search="%") == ["chitra"]
    assert admin.codes(site_id=far) == ["asha"]
    assert admin.codes(site_id=str(world.site_id), active=True) == ["bina", world.guard.user_code]
    assert admin.codes(active=False) == ["chitra"]

    pages, cursor = [], None
    while True:
        reply = admin.search(limit=3, cursor=cursor).json()
        pages.append([g["user_code"] for g in reply["guards"]])
        cursor = reply["next_cursor"]
        if cursor is None:
            break
    assert pages == [everyone[:3], everyone[3:]]
    assert outcome(admin.search(limit=101)) == (422, "validation_error")


def test_the_list_gives_the_last_4_digits_only(admin: GuardAdmin) -> None:
    world = admin.world
    response = admin.search()
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["guards"] == [
        {
            "id": str(world.guard.user_id),
            "user_code": world.guard.user_code,
            "name": "Test Guard",
            "active": True,
            "site_id": str(world.site_id),
            "mobile_last4": world.guard.mobile[-4:],
        }
    ]
    # Also when an admin searches by number: it is no way to find out whose it is.
    assert admin.codes(search=world.guard.mobile[-4:]) in ([], [world.guard.user_code])
    for reply in (response.text, admin.view(world.guard.user_id).text):
        assert world.guard.mobile[3:] not in reply
        assert "pin_hash" not in reply


def test_one_guard_with_shift_lock_and_last_guard(admin: GuardAdmin) -> None:
    world, user_id = admin.world, admin.world.guard.user_id
    quiet = admin.seen(user_id)
    assert (quiet["shift"], quiet["locked_until"]) == (None, None)
    assert (quiet["must_change_pin"], quiet["last_active_at_site"]) == (False, True)
    assert admin.view(user_id).headers["cache-control"] == "no-store"

    Entry.begin(world)
    shift = world.rows("SELECT * FROM shifts")[0]
    seen = admin.seen(user_id)["shift"]
    assert (seen["id"], seen["gate_id"], seen["gate_name"]) == (
        str(shift.id),
        str(world.gate_id),
        "Main gate",
    )

    for _ in range(5):
        world.login(pin=wrong(world.guard.pin))
    assert admin.seen(user_id)["locked_until"] is not None
    # A lock that has run out is none.
    world.as_owner(
        "UPDATE users SET locked_until = now() - interval '1 second' WHERE id = :u", u=user_id
    )
    assert admin.seen(user_id)["locked_until"] is None

    new = admin.add()
    assert admin.seen(new.user_id)["must_change_pin"] is True
    assert admin.seen(user_id)["last_active_at_site"] is False
    admin.switch_off(new.user_id)
    assert admin.seen(user_id)["last_active_at_site"] is True
    # Not true of somebody who is off already.
    assert admin.seen(new.user_id)["last_active_at_site"] is False
    assert outcome(admin.view("x")) == (422, "validation_error")


# Adding


def test_a_new_guard_signs_in_with_the_temporary_pin_and_must_change_it(admin: GuardAdmin) -> None:
    world, start = admin.world, len(admin.world.actions())
    response = admin.create(user_code="  Ravi-1 ", name=" Ravi Kumar ")
    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "no-store"
    assert set(response.json()) == {"id", "temporary_pin"}
    pin, user_id = response.json()["temporary_pin"], response.json()["id"]
    row = admin.row(user_id)
    assert (row.user_code, row.name, row.mobile) == ("ravi-1", "Ravi Kumar", MOBILE)
    assert (row.role, row.status, row.site_id) == ("guard", "active", world.site_id)
    assert (row.must_change_pin, row.failed_attempts, row.locked_until) == (True, 0, None)
    # Shown once: nothing gives it again, and it is stored as a hash only.
    assert re.fullmatch(r"[0-9]{6}", pin)
    assert pin not in row.pin_hash
    assert "pin" not in {name for name in admin.seen(user_id) if name != "must_change_pin"}
    event = admin.events(start)
    assert [(e.action, e.actor_type, e.actor_id, e.payload) for e in event] == [
        ("user.created", "admin", world.admin_id, {})
    ]
    assert (str(event[0].entity_id), event[0].site_id) == (user_id, world.site_id)

    guard = GuardRef(uuid.UUID(user_id), "ravi-1", pin, MOBILE)
    tokens = world.sign_in(guard)
    assert world.sms.sent[-1][0] == MOBILE
    assert tokens["must_change_pin"] is True
    assert outcome(world.get("/gates", tokens["access_token"])) == (403, "pin_change_required")
    changed = world.post(
        "/auth/change-pin", {"current_pin": pin, "new_pin": wrong(pin)}, tokens["access_token"]
    )
    assert world.get("/gates", changed.json()["access_token"]).status_code == 200
    assert outcome(world.login(guard)) == (401, "invalid_credentials")


def test_only_guards_can_be_added(admin: GuardAdmin) -> None:
    # A role in the body is not a field and changes nothing.
    response = admin.create(role="admin", status="disabled", must_change_pin=False)
    row = admin.row(response.json()["id"])
    assert (row.role, row.status, row.must_change_pin) == ("guard", "active", True)
    assert len(admin.world.rows("SELECT id FROM users WHERE role = 'admin'")) == 1


def test_a_user_code_is_used_once(admin: GuardAdmin) -> None:
    world, lost = admin.world, admin.add()
    before = _state(world)
    # Whatever else is wrong, also for a guard who was switched off and for an admin's login.
    for code in ("ravi", " RAVI ", "admin", world.guard.user_code):
        assert outcome(admin.create(user_code=code, mobile=OTHER)) == (409, "user_code_in_use")
    # Tried again because the reply was lost, with the PIN in it.
    assert outcome(admin.create(confirm_duplicate=True)) == (409, "user_code_in_use")
    assert _state(world) == before
    found = admin.search(search="ravi").json()["guards"]
    assert [guard["id"] for guard in found] == [str(lost.user_id)]
    pin = admin.post(f"/{lost.user_id}/reset-pin").json()["temporary_pin"]
    assert world.sign_in(GuardRef(lost.user_id, "ravi", pin, MOBILE))["must_change_pin"] is True

    admin.switch_off(lost.user_id)
    assert outcome(admin.create(mobile=OTHER)) == (409, "user_code_in_use")


def test_two_admins_with_the_same_code_at_once(admin: GuardAdmin) -> None:
    with ThreadPoolExecutor(4) as pool:
        replies = list(pool.map(lambda _: admin.create(confirm_duplicate=True), range(4)))
    assert sorted(r.status_code for r in replies) == [201, 409, 409, 409]
    assert {r.json()["code"] for r in replies if r.status_code == 409} == {"user_code_in_use"}
    assert admin.world.actions().count("user.created") == 3  # the world's two and this one


@pytest.mark.parametrize(
    ("changes", "refused"),
    [
        ({"user_code": "x"}, (422, "validation_error")),
        ({"user_code": "ravi kumar"}, (422, "validation_error")),
        ({"user_code": "रवि"}, (422, "validation_error")),
        ({"name": " "}, (422, "validation_error")),
        ({"name": "Ravi\nKumar"}, (422, "validation_error")),
        ({"site_id": None}, (422, "validation_error")),
        ({"mobile": "12345"}, (422, "mobile_invalid")),
        ({"mobile": FOREIGN}, (422, "country_code_not_allowed")),
        ({"site_id": str(uuid.uuid4())}, (404, "site_not_found")),
    ],
)
def test_a_bad_field_adds_nobody(
    admin: GuardAdmin, changes: dict[str, Any], refused: tuple[int, str]
) -> None:
    before = _state(admin.world)
    assert outcome(admin.create(**changes)) == refused
    assert _state(admin.world) == before


def test_a_closed_or_foreign_site_is_refused(
    admin: GuardAdmin, colleague: GuardRef, tenant_b: TenantRef
) -> None:
    closed = _site(admin.world)
    _close_site(admin.world, closed)
    before = _state(admin.world)
    for site_id in (closed, str(tenant_b.site_id)):
        assert outcome(admin.create(site_id=site_id)) == (404, "site_not_found")
        moved = admin.change(colleague.user_id, site_id=site_id)
        assert outcome(moved) == (404, "site_not_found")
    assert _state(admin.world) == before


# Mobiles


def test_a_mobile_in_use_is_a_question(admin: GuardAdmin, colleague: GuardRef) -> None:
    world, first = admin.world, admin.add()
    before = _state(world)
    asked = admin.create(user_code="second")
    assert outcome(asked) == (409, "guard_mobile_in_use")
    details = {"user_id": str(first.user_id), "user_name": "Ravi Kumar", "user_active": True}
    assert details.items() <= asked.json().items()
    also = admin.change(colleague.user_id, mobile=TYPED, name="Not saved")
    assert details.items() <= also.json().items()
    assert "12345" not in asked.text + also.text
    assert _state(world) == before

    assert admin.changed(colleague.user_id, mobile=TYPED, confirm_duplicate=True) == ["mobile"]
    # The same number again is no change, so there is nothing to ask.
    assert admin.changed(first.user_id, mobile=TYPED) == []
    assert admin.create(user_code="second", confirm_duplicate=True).status_code == 201


def test_a_guard_switched_off_counts_too(admin: GuardAdmin) -> None:
    first = admin.add()
    admin.switch_off(first.user_id)
    asked = admin.create(user_code="second").json()
    assert (asked["user_id"], asked["user_active"]) == (str(first.user_id), False)
    # An active one is named first, whatever the names are.
    active = admin.add("second", name="Zoya", confirm_duplicate=True)
    assert admin.create(user_code="third").json()["user_id"] == str(active.user_id)


def test_a_new_mobile_stops_the_old_otp_but_not_the_session(admin: GuardAdmin) -> None:
    world = admin.world
    entry = Entry.begin(world)
    pending = world.pending(device=uuid.uuid4())
    old_code = world.sms.last_code
    assert world.sms.sent[-1][0] == world.guard.mobile
    assert admin.changed(world.guard.user_id, mobile=TYPED) == ["mobile"]
    assert admin.seen(world.guard.user_id)["mobile_last4"] == "5678"

    # Still signed in, still on shift.
    assert world.get("/me", entry.token).json()["shift"] is not None
    assert entry.visit().status_code == 201
    assert _live_sessions(world, world.guard.user_id) == 1

    assert outcome(world.verify(pending, otp=old_code)) == (401, "otp_expired")
    assert world.post("/auth/otp/send", {"pending_token": pending}).status_code == 200
    assert world.sms.sent[-1][0] == MOBILE
    assert world.verify(pending, otp=world.sms.last_code).status_code == 200


# Changing


def test_only_what_changed_is_written(admin: GuardAdmin, colleague: GuardRef) -> None:
    world, user_id = admin.world, colleague.user_id
    start = len(world.actions())
    same = {"name": " Test Guard ", "mobile": colleague.mobile, "site_id": str(world.site_id)}
    assert admin.changed(user_id, **same) == admin.changed(user_id) == []
    assert len(world.actions()) == start
    assert admin.changed(user_id, name="Ravi Kumar") == ["name"]
    assert admin.row(user_id).name == "Ravi Kumar"
    assert admin.row(user_id).mobile == colleague.mobile
    for field in ("name", "mobile", "site_id"):
        assert outcome(admin.change(user_id, **{field: None})) == (422, "validation_error")
    for mobile, code in (("12345", "mobile_invalid"), (FOREIGN, "country_code_not_allowed")):
        assert outcome(admin.change(user_id, mobile=mobile, name="No")) == (422, code)
    # Neither is a field here.
    assert admin.changed(user_id, user_code="new", role="admin", status="disabled") == []
    assert len(world.actions()) == start + 1


def test_a_move_ends_the_shift_at_the_old_site(admin: GuardAdmin, colleague: GuardRef) -> None:
    world, user_id = admin.world, admin.world.guard.user_id
    entry, far = Entry.begin(world), _site(admin.world)
    far_gate = provisioning.create_gate(
        world.owner_engine, world.tenant_id, site_id=uuid.UUID(far), name="Far gate"
    )
    tokens = world.sign_in(colleague, device=uuid.uuid4())
    start = len(world.actions())
    # Not asked: a colleague is active at the old site.
    assert admin.changed(user_id, name="Ravi", site_id=far) == ["name", "site_id"]
    old, new = str(world.site_id), far
    assert [(e.action, str(e.site_id), e.payload) for e in admin.events(start)] == [
        ("shift.ended", old, {"gate_id": str(world.gate_id), "ended_how": "admin"}),
        ("user.updated", new, {"field": "name"}),
        ("user.updated", new, {"field": "site", "old_site_id": old, "new_site_id": new}),
    ]
    assert {(e.actor_type, e.actor_id) for e in admin.events(start)} == {("admin", world.admin_id)}
    assert (_shifts(world, user_id), _live_sessions(world, user_id)) == (["admin"], 0)
    assert outcome(world.get("/me", entry.token)) == (401, "session_ended")
    # The colleague is not touched.
    assert world.get("/me", tokens["access_token"]).status_code == 200

    # The next shift is at the new site only.
    token = world.sign_in()["access_token"]
    assert [gate["name"] for gate in world.get("/gates", token).json()] == ["Far gate"]
    refused = world.post("/shifts/start", {"gate_id": str(world.gate_id)}, token)
    assert outcome(refused) == (404, "gate_not_found")
    assert world.post("/shifts/start", {"gate_id": str(far_gate)}, token).status_code == 200


# Switching off and on


def test_disabling_ends_everything_at_once(admin: GuardAdmin, colleague: GuardRef) -> None:
    world, user_id = admin.world, admin.world.guard.user_id
    tokens = world.sign_in()
    world.post("/shifts/start", {"gate_id": str(world.gate_id)}, tokens["access_token"])
    backup = admin.post(f"/{user_id}/backup-code").json()["backup_code"]
    pending = world.pending(device=uuid.uuid4())
    code, start = world.sms.last_code, len(world.actions())

    assert admin.disable(user_id).status_code == 204
    events = admin.events(start)
    assert [(e.action, e.entity_type, e.payload) for e in events] == [
        ("shift.ended", "shift", {"gate_id": str(world.gate_id), "ended_how": "admin"}),
        ("user.disabled", "user", {}),
    ]
    assert {(e.actor_type, e.actor_id) for e in events} == {("admin", world.admin_id)}
    assert (_shifts(world, user_id), _live_sessions(world, user_id)) == (["admin"], 0)
    assert admin.seen(user_id)["active"] is False
    assert outcome(world.refresh(tokens["refresh_token"])) == (401, "session_ended")
    assert outcome(world.verify(pending, otp=code)) == (401, "invalid_credentials")
    assert outcome(world.login()) == (401, "invalid_credentials")

    # Again changes nothing.
    before = _state(world)
    assert admin.disable(user_id).status_code == 204
    assert _state(world) == before

    # On again: the old PIN works, but nothing that was ended comes back.
    assert admin.enable(user_id).status_code == 204
    assert (world.last_event().action, world.last_event().payload) == ("user.enabled", {})
    assert world.last_event().actor_id == world.admin_id
    before = _state(world)
    assert admin.enable(user_id).status_code == 204
    assert _state(world) == before
    assert outcome(world.refresh(tokens["refresh_token"])) == (401, "session_ended")
    assert outcome(world.get("/me", tokens["access_token"])) == (401, "session_ended")
    pending = world.pending()
    assert outcome(world.verify(pending, backup_code=backup)) == (401, "backup_code_invalid")
    signed_in = world.sign_in()
    assert signed_in["must_change_pin"] is False
    assert world.get("/me", signed_in["access_token"]).json()["shift"] is None


def test_the_last_active_guard_of_a_site_needs_a_confirmation(admin: GuardAdmin) -> None:
    world, user_id, far = admin.world, admin.world.guard.user_id, _site(admin.world)
    token = Entry.begin(world).token
    # An active guard elsewhere and one here who is off do not help this site.
    admin.add("far", new_mobile(), site_id=far)
    off = admin.add("off", new_mobile())
    admin.switch_off(off.user_id)
    before = _state(world)
    for response in (
        admin.disable(user_id),
        admin.disable(user_id, confirm_last_guard=False),
        admin.change(user_id, site_id=far),
        admin.change(user_id, site_id=far, name="Not saved", mobile=TYPED, confirm_duplicate=True),
    ):
        assert outcome(response) == (409, "last_active_guard")
    assert _state(world) == before
    assert world.get("/me", token).json()["shift"] is not None

    # Not asked for another change, for the same site, or for somebody who is off.
    assert admin.changed(user_id, name="Ravi", site_id=str(world.site_id)) == ["name"]
    assert admin.disable(off.user_id).status_code == 204
    assert admin.changed(off.user_id, site_id=far) == ["site_id"]

    confirmed = {"site_id": far, "confirm_last_guard": True}
    assert admin.changed(user_id, **confirmed) == ["site_id"]
    # Now one of two at the new site.
    assert admin.disable(user_id).status_code == 204


def test_disabling_the_last_guard_with_the_confirmation(admin: GuardAdmin) -> None:
    user_id = admin.world.guard.user_id
    assert admin.disable(user_id, confirm_last_guard=True).status_code == 204
    assert admin.seen(user_id)["active"] is False


def test_two_questions_need_two_answers(admin: GuardAdmin) -> None:
    world, far = admin.world, _site(admin.world)
    admin.add(site_id=far)
    body: dict[str, Any] = {"site_id": far, "mobile": TYPED}
    before = _state(world)
    for answer, question in (
        ({}, "last_active_guard"),
        ({"confirm_duplicate": True}, "last_active_guard"),
        ({"confirm_last_guard": True}, "guard_mobile_in_use"),
    ):
        response = admin.change(world.guard.user_id, **body, **answer)
        assert outcome(response) == (409, question)
    assert _state(world) == before
    both = {"confirm_duplicate": True, "confirm_last_guard": True}
    assert admin.changed(world.guard.user_id, **body, **both) == ["mobile", "site_id"]


# An access token without a session


@dataclass
class Request:
    method: str
    path: str  # as in the API docs
    url: str
    options: dict[str, Any]

    def send(self, world: World, token: str) -> httpx.Response:
        headers = bearer(token) | self.options.get("headers", {})
        options = {k: v for k, v in self.options.items() if k != "headers"}
        response: httpx.Response = world.client.request(
            self.method, API_PREFIX + self.url, headers=headers, **options
        )
        return response


@dataclass
class Gate:
    """A guard in the middle of the day, and one good request for every guard endpoint."""

    world: World
    token: str
    refresh_token: str
    requests: list[Request]


def _request(method: str, path: str, body: Any = None, **options: Any) -> Request:
    template, _, found = path.partition("|")
    url = re.sub(r"\{\w+\}", found, template)
    if body is not None:
        options["json"] = body
    return Request(method, template.partition("?")[0], url, options)


def _key() -> dict[str, Any]:
    return {"headers": {"Idempotency-Key": str(uuid.uuid4())}}


@pytest.fixture
def gate(world: World) -> Gate:
    tokens = world.sign_in()
    entry = Entry(world, tokens["access_token"])
    main = {"gate_id": str(world.gate_id)}
    assert world.post("/shifts/start", main, entry.token).status_code == 200
    approval = Approval.begin(entry)
    first = approval.ask()
    approval.a_minute_later()
    second = Entry(world, entry.token)
    forced = str(second.visit().json()["id"])

    world.set("otp_at_check_in", "true")
    third = Entry(world, entry.token)
    otp_token = third.otp_token()
    to_verify, to_override = new_mobile(), new_mobile()
    for mobile in (to_override, to_override, to_verify):
        assert entry.send(mobile).status_code == 200
    code = world.sms.last_code
    visit = third.body(otp_token=otp_token)
    override = {"mobile": to_override, "reason_code": "sms_not_received", "note": NOTE}
    check_out = f"/visits/{{visit_id}}/check-out|{first}"
    force_out = f"/visits/{{visit_id}}/force-out|{forced}"
    pins = {"current_pin": world.guard.pin, "new_pin": wrong(world.guard.pin)}
    return Gate(
        world,
        entry.token,
        tokens["refresh_token"],
        [
            _request("GET", "/me"),
            _request("GET", "/gates"),
            _request("POST", "/hosts/search", {}),
            _request("POST", "/photos", files={"file": ("x.jpg", JPEG, "image/jpeg")}),
            _request("POST", "/otp/verify", {"mobile": to_verify, "otp": code}),
            _request("POST", "/otp/send", {"mobile": new_mobile()}),
            _request("POST", "/otp/override", override),
            _request("POST", "/visitors/lookup", {"mobile": third.mobile, "otp_token": otp_token}),
            _request("POST", "/visits", visit, **_key()),
            _request("GET", "/visits/on-site"),
            _request("GET", "/visits/approvals?state=pending"),
            _request("GET", f"/visits/{{visit_id}}/approval|{first}"),
            _request("GET", f"/visits/{{visit_id}}/photo|{first}"),
            _request("POST", f"/visits/{{visit_id}}/resend-link|{first}", **_key()),
            _request("POST", "/checkout/lookup", {"mobile": entry.mobile}),
            _request("POST", check_out, {"mobile": entry.mobile}, **_key()),
            _request("POST", force_out, {"reason_code": "left_unseen"}, **_key()),
            _request("POST", "/shifts/start", main),
            _request("POST", "/shifts/end"),
            _request("POST", "/auth/change-pin", pins),
        ],
    )


def test_the_list_holds_every_guard_endpoint(gate: Gate) -> None:
    """A new guard endpoint fails here until it is checked below."""
    guards = {
        (method.upper(), path.removeprefix(API_PREFIX))
        for path, methods in app.openapi()["paths"].items()
        for method in methods
        if (method.upper(), path) not in OPEN and not path.startswith(f"{API_PREFIX}/admin/")
    }
    listed = {(request.method, request.path) for request in gate.requests}
    # Signing out is safe to repeat, so it does not mind a session that is over.
    assert guards - listed == {("POST", "/auth/logout")}
    assert listed <= guards


def test_a_guard_with_a_live_session_does_everything(gate: Gate) -> None:
    for request in gate.requests:
        response = request.send(gate.world, gate.token)
        assert response.status_code in (200, 201), (request.path, response.text)


def _disable(admin: GuardAdmin) -> None:
    admin.switch_off(admin.world.guard.user_id)


def _disable_and_enable(admin: GuardAdmin) -> None:
    _disable(admin)
    assert admin.enable(admin.world.guard.user_id).status_code == 204


def _move(admin: GuardAdmin) -> None:
    admin.changed(admin.world.guard.user_id, site_id=_site(admin.world), confirm_last_guard=True)


def _reset_pin(admin: GuardAdmin) -> None:
    assert admin.post(f"/{admin.world.guard.user_id}/reset-pin").status_code == 200


def _block(admin: GuardAdmin) -> None:
    admin.block(admin.devices(user_id=admin.world.guard.user_id)[0]["id"])


def _suspend(admin: GuardAdmin) -> None:
    world = admin.world
    world.as_owner("UPDATE tenants SET status = 'suspended' WHERE id = :t", t=world.tenant_id)


@pytest.mark.parametrize(
    ("end", "shift"),
    [
        (_disable, "admin"),
        (_disable_and_enable, "admin"),
        (_move, "admin"),
        # As before this slice: the shift ends at the next sign-in.
        (_reset_pin, None),
        (_block, "admin"),
        (_suspend, None),
    ],
)
def test_an_old_token_is_refused_everywhere(
    gate: Gate, admin: GuardAdmin, end: Callable[[GuardAdmin], None], shift: str | None
) -> None:
    world = gate.world
    end(admin)
    assert _shifts(world, world.guard.user_id) == [shift]
    before = _state(world)
    for request in gate.requests:
        response = request.send(world, gate.token)
        assert outcome(response) == (401, "session_ended"), request.path
    refreshed = world.refresh(gate.refresh_token)
    assert outcome(refreshed) == (401, "session_ended")
    assert _state(world) == before


@pytest.mark.parametrize("end", [_disable, _move, _reset_pin, _block])
def test_signing_out_works_without_a_session(
    gate: Gate, admin: GuardAdmin, end: Callable[[GuardAdmin], None]
) -> None:
    end(admin)
    before = _state(gate.world)
    for _ in range(2):
        assert gate.world.post("/auth/logout", token=gate.token).status_code == 204
    assert _state(gate.world) == before


# At the same moment


def _in_turn(
    world: World, held: str, held_id: uuid.UUID, *jobs: Callable[[], httpx.Response]
) -> list[httpx.Response]:
    """Run the jobs so that they really meet: each waits for a row this holds, in this order."""
    waiting = (
        "SELECT count(*) FROM pg_stat_activity "
        "WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    started = []
    with ThreadPoolExecutor(len(jobs)) as pool:
        with tenant_session(world.tenant_id, engine=world.owner_engine) as session:
            session.execute(text(held), {"id": held_id})
            for number, job in enumerate(jobs, start=1):
                started.append(pool.submit(job))
                give_up = time.monotonic() + 10
                while world.rows(waiting)[0][0] < number:
                    assert time.monotonic() < give_up, "this one did not wait"
                    time.sleep(0.01)
    return [job.result() for job in started]


GUARD_ROW = "SELECT id FROM users WHERE id = :id FOR UPDATE"
DEVICE_ROWS = "SELECT id FROM guard_devices WHERE device_uid = :id FOR UPDATE"


@pytest.mark.parametrize("disable_first", [True, False])
@pytest.mark.parametrize("what", ["check-in", "shift start", "refresh"])
def test_nothing_survives_a_disable_at_the_same_moment(
    admin: GuardAdmin, what: str, disable_first: bool
) -> None:
    world, user_id = admin.world, admin.world.guard.user_id
    tokens = world.sign_in()
    entry = Entry(world, tokens["access_token"])
    main = {"gate_id": str(world.gate_id)}
    if what == "check-in":
        assert world.post("/shifts/start", main, entry.token).status_code == 200
        body = entry.body()

    def work() -> httpx.Response:
        if what == "check-in":
            return entry.post_visit(body)
        if what == "shift start":
            return world.post("/shifts/start", main, entry.token)
        return world.refresh(tokens["refresh_token"])

    def disable() -> httpx.Response:
        return admin.disable(user_id, confirm_last_guard=True)

    if disable_first:
        off, done = _in_turn(world, GUARD_ROW, user_id, disable, work)
        assert outcome(done) == (401, "session_ended")
        assert entry.count_visits() == 0
    else:
        done, off = _in_turn(world, GUARD_ROW, user_id, work, disable)
        assert done.status_code in (200, 201), done.text
        assert entry.count_visits() == (what == "check-in")
    assert off.status_code == 204

    token = entry.token
    if what == "refresh" and not disable_first:
        token = done.json()["access_token"]
        assert outcome(world.refresh(done.json()["refresh_token"])) == (401, "session_ended")
    assert outcome(world.get("/me", token)) == (401, "session_ended")
    assert _live_sessions(world, user_id) == 0
    assert None not in _shifts(world, user_id)
    with tenant_session(world.tenant_id, engine=world.app_engine) as session:
        assert verify_chain(session, world.tenant_id) is None


@pytest.mark.parametrize("block_first", [True, False])
def test_a_first_sign_in_while_the_phone_is_blocked(admin: GuardAdmin, block_first: bool) -> None:
    world, phone, newcomer = admin.world, uuid.uuid4(), admin.world.add_guard()
    world.sign_in(device=phone)
    pending = world.pending(newcomer, device=phone)
    code, path = world.sms.last_code, f"/admin/devices/{admin.devices()[0]['id']}/revoke"

    def sign_in() -> httpx.Response:
        return world.verify(pending, otp=code)

    def block() -> httpx.Response:
        return world.post(path, None, admin.token)

    if block_first:
        blocked, signed_in = _in_turn(world, DEVICE_ROWS, phone, block, sign_in)
        assert outcome(signed_in) == (401, "device_revoked")
    else:
        # The block has already looked up who uses the phone when this guard is added to it.
        signed_in, blocked = _in_turn(world, DEVICE_ROWS, phone, sign_in, block)
        assert signed_in.status_code == 200
        token = signed_in.json()["access_token"]
        assert outcome(world.get("/me", token)) == (401, "session_ended")
        assert len(admin.devices()) == 2
    assert blocked.status_code == 204
    assert _live_sessions(world, newcomer.user_id) == 0
    assert all(device["revoked_at"] for device in admin.devices())


# Devices


def test_the_device_list_filters(admin: GuardAdmin, colleague: GuardRef) -> None:
    world, far = admin.world, _site(admin.world)
    away = add_guard(world.owner_engine, world.tenant_id, uuid.UUID(far))
    phones = {guard.user_id: uuid.uuid4() for guard in (world.guard, colleague, away)}
    for guard in (world.guard, colleague, away):
        world.sign_in(guard, device=phones[guard.user_id])

    def users(**query: Any) -> set[str]:
        return {device["user_id"] for device in admin.devices(**query)}

    first, second, third = (str(guard.user_id) for guard in (world.guard, colleague, away))
    assert users() == {first, second, third}
    assert users(user_id=second) == {second}
    assert users(site_id=world.site_id) == {first, second}
    assert users(site_id=far) == {third}
    shown = admin.devices(user_id=third)[0]
    assert (shown["site_id"], shown["user_code"]) == (far, away.user_code)
    assert "mobile" not in shown

    admin.block(shown["id"])
    assert users(revoked="true") == {third}
    assert users(revoked="false") == {first, second}
    assert users(revoked="true", site_id=world.site_id) == set()
    assert users(user_id=uuid.uuid4()) == set()
    # The filters go on over the pages.
    reply = world.get(f"/admin/devices?limit=1&site_id={world.site_id}", admin.token).json()
    rest = admin.devices(site_id=world.site_id, limit=1, cursor=reply["next_cursor"])
    assert {reply["items"][0]["user_id"], rest[0]["user_id"]} == {first, second}
    assert outcome(world.get("/admin/devices?user_id=x", admin.token)) == (422, "validation_error")


def test_blocking_a_phone_ends_the_work_on_it(admin: GuardAdmin, colleague: GuardRef) -> None:
    world, world_guard = admin.world, admin.world.guard
    shared, own = uuid.uuid4(), uuid.uuid4()
    # Once on the shared phone, and now on another one.
    world.sign_in(world_guard, device=shared)
    elsewhere = Entry.begin(world, world_guard, device=own)
    here = Entry.begin(world, colleague, device=shared)
    device_id = next(
        d["id"]
        for d in admin.devices(user_id=world_guard.user_id)
        if d["device_uid"] == str(shared)
    )
    start = len(world.actions())
    admin.block(device_id)

    assert outcome(world.get("/me", here.token)) == (401, "session_ended")
    assert _shifts(world, colleague.user_id) == ["admin"]
    assert world.get("/me", elsewhere.token).json()["shift"] is not None
    assert _shifts(world, world_guard.user_id) == [None]
    events = admin.events(start)
    assert [(e.action, e.payload) for e in events] == [
        ("shift.ended", {"gate_id": str(world.gate_id), "ended_how": "admin"}),
        ("device.revoked", {"user_id": str(world_guard.user_id), "device_id": device_id}),
    ]
    assert {(e.actor_type, e.actor_id) for e in events} == {("admin", world.admin_id)}
    revoked = admin.devices(revoked="true")
    assert {d["user_id"] for d in revoked} == {str(world_guard.user_id), str(colleague.user_id)}

    before = _state(world)
    for device in revoked:
        admin.block(device["id"])
    assert _state(world) == before
    assert outcome(world.login(colleague, device=shared)) == (401, "device_revoked")
    assert world.login(colleague, device=uuid.uuid4()).status_code == 200


# The trail and the logs


def test_every_change_is_audited_as_the_admin(admin: GuardAdmin) -> None:
    world, near, far = admin.world, str(admin.world.site_id), _site(admin.world)
    start = len(world.actions())
    guard = admin.add(name="Zebunnisa")
    changes = {"name": "Farzana", "mobile": OTHER, "site_id": far}
    assert admin.changed(guard.user_id, **changes) == list(changes)
    backup = admin.post(f"/{guard.user_id}/backup-code").json()["backup_code"]
    admin.switch_off(guard.user_id)
    admin.enable(guard.user_id)
    # Looking and refusals leave nothing.
    admin.view(guard.user_id)
    admin.search(search="Farzana")
    admin.change(guard.user_id, mobile="12345")
    admin.create(mobile=OTHER)

    events = admin.events(start)
    assert {(e.actor_type, e.actor_id) for e in events} == {("admin", world.admin_id)}
    users = [e for e in events if e.action.startswith("user.")]
    assert {(e.entity_type, e.entity_id) for e in users} == {("user", guard.user_id)}
    assert [(e.action, e.payload) for e in users] == [
        ("user.created", {}),
        ("user.updated", {"field": "name"}),
        ("user.updated", {"field": "mobile"}),
        ("user.updated", {"field": "site", "old_site_id": near, "new_site_id": far}),
        ("user.disabled", {}),
        ("user.enabled", {}),
    ]
    kept = str([(e.action, e.entity_type, e.payload) for e in admin.events()])
    for personal in ("Zebunnisa", "Farzana", MOBILE[3:], OTHER[3:], guard.pin, backup, "ravi"):
        assert personal not in kept
    with tenant_session(world.tenant_id, engine=world.app_engine) as session:
        assert verify_chain(session, world.tenant_id) is None


def test_nothing_personal_is_logged_or_repeated(
    admin: GuardAdmin, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    guard = admin.add(name="Zebunnisa")
    admin.changed(guard.user_id, mobile=OTHER)
    admin.search(search="Zebunnisa")
    pin = admin.post(f"/{guard.user_id}/reset-pin").json()["temporary_pin"]
    backup = admin.post(f"/{guard.user_id}/backup-code").json()["backup_code"]
    errors = [
        admin.create(name="Bina", user_code="bina", mobile=OTHER),
        admin.create(name="Bina", user_code="bina", mobile=FOREIGN),
        admin.create(name="Bina", user_code="bina", mobile="981234567"),
        admin.create(name="", mobile=TYPED),
        admin.create(),
        admin.change(guard.user_id, mobile=FOREIGN),
        admin.change(guard.user_id, mobile=TYPED, name=None),
        admin.change(uuid.uuid4(), mobile=TYPED),
    ]
    assert [r.status_code for r in errors] == [409, 422, 422, 422, 409, 422, 422, 404]
    replies = "".join(r.text for r in errors)
    printed = capfd.readouterr()
    output = caplog.text + printed.out + printed.err
    # The requests themselves were logged, so the checks below look at something.
    assert f"/admin/users/{guard.user_id}" in output
    for mobile in (TYPED, MOBILE[3:], OTHER[3:], FOREIGN[1:], "981234567"):
        assert mobile not in output
        assert mobile not in replies
    for secret in (guard.pin, pin):
        # Whole numbers only: six digits can turn up inside a random ID.
        assert not re.search(rf"\b{secret}\b", output)
        assert secret not in replies
    assert backup not in output + replies
    assert "Zebunnisa" not in output
