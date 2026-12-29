"""The admin's client settings: look at them and change them, all or none."""

import logging
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from sqlalchemy import Row, text

from app.cli import main
from app.db import tenant_session
from app.services import provisioning, tenant_settings
from app.services.audit import AUDIT_LOCK_NAMESPACE, verify_chain
from app.services.guards import SYSTEM, Actor
from app.settings import get_settings
from tests.entry import Entry, outcome
from tests.helpers import TenantRef, World, open_admin_session
from tests.test_admin_guards import _in_turn

DEFAULTS: dict[str, Any] = {
    "otp_at_check_in": False,
    "otp_at_check_out": False,
    "allowed_country_codes": ["+91"],
    "approval_expiry_minutes": 30,
    "guard_session_hours": 6,
}
LIMITS = {
    "otp_at_check_in": (None, None),
    "otp_at_check_out": (None, None),
    "allowed_country_codes": (1, 10),
    "approval_expiry_minutes": (5, 1440),
    "guard_session_hours": (1, 12),
}
TENANT_ROW = "SELECT id FROM tenants WHERE id = :id FOR UPDATE"


def _change(value: Any, expected: Any) -> dict[str, Any]:
    return {"value": value, "expected_value": expected}


@dataclass
class SettingsAdmin:
    world: World
    token: str | None
    user_id: uuid.UUID

    def get(self) -> httpx.Response:
        return self.world.get("/admin/settings", self.token)

    def values(self) -> dict[str, Any]:
        response = self.get()
        assert response.status_code == 200, response.text
        return {name: info["value"] for name, info in response.json()["settings"].items()}

    def patch(self, **changes: Any) -> httpx.Response:
        return self.world.patch("/admin/settings", changes, self.token)

    def changed(self, **changes: Any) -> list[str]:
        response = self.patch(**changes)
        assert response.status_code == 200, response.text
        return list(response.json()["changed"])

    def stored(self) -> dict[str, Any]:
        return dict(self.world.rows("SELECT settings FROM tenants")[0].settings)

    def events(self) -> list[Row[Any]]:
        return self.world.rows(
            "SELECT * FROM audit_events WHERE action = 'settings.changed' ORDER BY seq"
        )


@pytest.fixture
def admin(world: World) -> SettingsAdmin:
    return SettingsAdmin(world, world.admin_token(), world.admin_id)


def _second_admin(world: World, tenant_id: uuid.UUID) -> SettingsAdmin:
    user = provisioning.create_user(
        world.owner_engine,
        tenant_id,
        role="admin",
        user_code="second",
        name="Second Admin",
        site_id=None,
        mobile=None,
    )
    return SettingsAdmin(world, open_admin_session(world.app_engine, tenant_id, user.id), user.id)


@pytest.fixture
def colleague(world: World) -> SettingsAdmin:
    return _second_admin(world, world.tenant_id)


@pytest.fixture
def stranger(world: World, tenant_b: TenantRef) -> SettingsAdmin:
    return _second_admin(world, tenant_b.tenant_id)


# looking


def test_each_setting_comes_with_its_default_and_limits(admin: SettingsAdmin) -> None:
    assert set(DEFAULTS) == set(tenant_settings.SETTING_NAMES)
    admin.world.set("guard_session_hours", "8")
    response = admin.get()
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "settings": {
            name: {
                "value": 8 if name == "guard_session_hours" else default,
                "default": default,
                "minimum": LIMITS[name][0],
                "maximum": LIMITS[name][1],
            }
            for name, default in DEFAULTS.items()
        },
        "display_utc_offset_minutes": get_settings().display_utc_offset_minutes,
    }


# changing


@pytest.mark.parametrize(
    ("name", "value", "audited"),
    [
        ("otp_at_check_in", True, (False, True)),
        ("otp_at_check_out", True, (False, True)),
        ("allowed_country_codes", ["+971", "+91"], ("91", "971.91")),
        ("allowed_country_codes", [f"+{n}" for n in range(20, 30)], None),
        ("approval_expiry_minutes", 5, (30, 5)),
        ("approval_expiry_minutes", 1440, (30, 1440)),
        ("guard_session_hours", 1, (6, 1)),
        ("guard_session_hours", 12, (6, 12)),
    ],
)
def test_each_setting_can_be_changed(
    admin: SettingsAdmin, name: str, value: Any, audited: tuple[Any, Any] | None
) -> None:
    assert admin.changed(**{name: _change(value, DEFAULTS[name])}) == [name]
    assert admin.values() == DEFAULTS | {name: value}
    # Only what was changed is stored: the rest keeps following the defaults.
    assert admin.stored() == {name: value}
    [event] = admin.events()
    if audited is not None:
        assert (event.payload["old_value"], event.payload["new_value"]) == audited


def test_every_real_change_is_audited_once(admin: SettingsAdmin) -> None:
    changed = admin.changed(
        guard_session_hours=_change(9, 6),
        otp_at_check_in=_change(True, False),
        # This one has the value already.
        approval_expiry_minutes=_change(30, 30),
        allowed_country_codes=_change(["+91", "+971"], ["+91"]),
    )
    names = ["otp_at_check_in", "allowed_country_codes", "guard_session_hours"]
    assert changed == names
    events, world = admin.events(), admin.world
    # The whole payload: nothing personal, and nothing about who was signed in.
    assert [e.payload for e in events] == [
        {"setting": "otp_at_check_in", "old_value": False, "new_value": True},
        {"setting": "allowed_country_codes", "old_value": "91", "new_value": "91.971"},
        {"setting": "guard_session_hours", "old_value": 6, "new_value": 9},
    ]
    assert {(e.actor_type, e.actor_id, e.entity_type, e.entity_id, e.site_id) for e in events} == {
        ("admin", admin.user_id, "tenant", world.tenant_id, None)
    }
    with tenant_session(world.tenant_id, engine=world.app_engine) as session:
        assert verify_chain(session, world.tenant_id) is None


def test_a_change_applies_to_the_gate_at_once(entry: Entry) -> None:
    admin = SettingsAdmin(entry.world, entry.world.admin_token(), entry.world.admin_id)
    assert entry.lookup().status_code == 200
    assert admin.changed(otp_at_check_in=_change(True, False)) == ["otp_at_check_in"]
    assert outcome(entry.lookup()) == (403, "otp_required")


# refused values


@pytest.mark.parametrize(
    ("name", "value", "reason"),
    [
        ("plan", "paid", "unknown"),
        ("display_utc_offset_minutes", 0, "unknown"),
        ("otp_at_check_in", 1, "wrong_type"),
        ("otp_at_check_in", "true", "wrong_type"),
        ("otp_at_check_out", None, "wrong_type"),
        ("guard_session_hours", True, "wrong_type"),
        ("guard_session_hours", "8", "wrong_type"),
        ("guard_session_hours", 6.5, "wrong_type"),
        ("approval_expiry_minutes", True, "wrong_type"),
        ("allowed_country_codes", "+91", "wrong_type"),
        ("allowed_country_codes", [91], "wrong_type"),
        ("guard_session_hours", 0, "out_of_range"),
        ("guard_session_hours", 13, "out_of_range"),
        ("approval_expiry_minutes", 4, "out_of_range"),
        ("approval_expiry_minutes", 1441, "out_of_range"),
        ("allowed_country_codes", ["91"], "bad_code"),
        ("allowed_country_codes", ["+0"], "bad_code"),
        ("allowed_country_codes", ["+91", "+1234"], "bad_code"),
        ("allowed_country_codes", ["+91", "+971", "+91"], "duplicate"),
        ("allowed_country_codes", [], "empty"),
        ("allowed_country_codes", [f"+{n}" for n in range(20, 31)], "too_many"),
    ],
)
def test_a_bad_value_is_named_and_nothing_is_written(
    admin: SettingsAdmin, name: str, value: Any, reason: str
) -> None:
    good = {"otp_at_check_in": True, "guard_session_hours": 8}
    changes = {n: _change(v, DEFAULTS[n]) for n, v in good.items()}
    response = admin.patch(**changes | {name: _change(value, DEFAULTS.get(name))})
    assert outcome(response) == (422, "setting_invalid")
    assert (response.json()["setting"], response.json()["reason"]) == (name, reason)
    assert (admin.stored(), admin.events()) == ({}, [])


@pytest.mark.parametrize(
    "body",
    [
        {"guard_session_hours": 8},
        {"guard_session_hours": {"value": 8}},
        {"guard_session_hours": {"expected_value": 6}},
        {"guard_session_hours": {"value": 8, "expected_value": 6, "tenant_id": "x"}},
        [],
    ],
)
def test_the_seen_value_is_always_needed(admin: SettingsAdmin, body: Any) -> None:
    response = admin.world.patch("/admin/settings", body, admin.token)
    assert outcome(response) == (422, "validation_error")
    assert admin.stored() == {}


# changed by somebody else


@pytest.mark.parametrize(
    ("name", "value", "seen", "current"),
    [
        # Nothing is stored, so the default is the value in effect.
        ("guard_session_hours", 8, 7, 6),
        ("guard_session_hours", 8, None, 6),
        ("otp_at_check_in", True, 0, False),
        ("allowed_country_codes", ["+971"], ["+91", "+971"], ["+91"]),
    ],
)
def test_a_value_the_admin_did_not_see_is_not_overwritten(
    admin: SettingsAdmin, name: str, value: Any, seen: Any, current: Any
) -> None:
    changes = {"approval_expiry_minutes": _change(45, 30), name: _change(value, seen)}
    response = admin.patch(**changes)
    assert outcome(response) == (409, "setting_changed")
    assert response.json()["setting"] == name
    assert response.json()["current_value"] == current
    assert type(response.json()["current_value"]) is type(current)
    assert (admin.stored(), admin.events()) == ({}, [])


def test_the_order_of_the_country_codes_counts(admin: SettingsAdmin) -> None:
    """The first one is the default code."""
    admin.world.set("allowed_country_codes", "+91,+971")
    swapped = ["+971", "+91"]
    response = admin.patch(allowed_country_codes=_change(["+971"], swapped))
    assert outcome(response) == (409, "setting_changed")
    seen = ["+91", "+971"]
    assert admin.changed(allowed_country_codes=_change(swapped, seen)) == ["allowed_country_codes"]
    assert admin.values()["allowed_country_codes"] == swapped


def test_the_value_it_already_has_changes_nothing(admin: SettingsAdmin) -> None:
    change = _change(8, 6)
    assert admin.changed(guard_session_hours=change) == ["guard_session_hours"]
    # The same request again, as after a lost reply: the seen value is old by now.
    assert admin.changed(guard_session_hours=change) == []
    # A default that is sent back is not stored either.
    assert admin.changed(otp_at_check_out=_change(False, True)) == []
    assert admin.changed() == []
    assert admin.stored() == {"guard_session_hours": 8}
    assert len(admin.events()) == 1


@pytest.mark.parametrize("swap", [False, True])
def test_two_admins_with_the_same_setting(
    admin: SettingsAdmin, colleague: SettingsAdmin, swap: bool
) -> None:
    """The later one waits, and is then told what the first one saved."""
    jobs = [(admin, 8), (colleague, 10)]
    if swap:
        jobs.reverse()
    (first, saved), (second, other) = jobs
    replies = _in_turn(
        admin.world,
        TENANT_ROW,
        admin.world.tenant_id,
        lambda: first.patch(guard_session_hours=_change(saved, 6)),
        lambda: second.patch(guard_session_hours=_change(other, 6)),
    )
    assert replies[0].status_code == 200
    assert outcome(replies[1]) == (409, "setting_changed")
    assert replies[1].json()["current_value"] == saved
    assert admin.stored() == {"guard_session_hours": saved}
    [event] = admin.events()
    assert event.actor_id == first.user_id


@pytest.mark.parametrize("swap", [False, True])
def test_two_admins_with_different_settings_both_succeed(
    admin: SettingsAdmin, colleague: SettingsAdmin, swap: bool
) -> None:
    """All settings are in one column, so neither may write back an old copy of the other's."""
    first, second = (colleague, admin) if swap else (admin, colleague)
    replies = _in_turn(
        admin.world,
        TENANT_ROW,
        admin.world.tenant_id,
        lambda: first.patch(guard_session_hours=_change(8, 6)),
        lambda: second.patch(otp_at_check_in=_change(True, False)),
    )
    assert [r.status_code for r in replies] == [200, 200]
    assert admin.stored() == {"guard_session_hours": 8, "otp_at_check_in": True}
    assert [e.actor_id for e in admin.events()] == [first.user_id, second.user_id]


def test_a_change_does_not_lock_out_the_gate(admin: SettingsAdmin) -> None:
    """A gate action holds the audit chain while it needs the client's row for a foreign key.

    A change of settings holds that row and waits for the chain. With a stronger lock on the
    row, the two would wait for each other.
    """
    world = admin.world
    waiting = (
        "SELECT count(*) FROM pg_stat_activity "
        "WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    with ThreadPoolExecutor(1) as pool:
        with tenant_session(world.tenant_id, engine=world.owner_engine) as session:
            session.execute(
                text("SELECT pg_advisory_xact_lock(:space, hashtext(:id))"),
                {"space": AUDIT_LOCK_NAMESPACE, "id": str(world.tenant_id)},
            )
            job = pool.submit(lambda: admin.patch(guard_session_hours=_change(8, 6)))
            give_up = time.monotonic() + 10
            while world.rows(waiting)[0][0] < 1:
                assert time.monotonic() < give_up, "the change did not wait"
                time.sleep(0.01)
            session.execute(text("SET LOCAL lock_timeout = '2s'"))
            session.execute(
                text("INSERT INTO sites (tenant_id, name) VALUES (:t, 'New')"),
                {"t": world.tenant_id},
            )
    assert job.result().status_code == 200


# who may


def test_another_client_is_out_of_reach(admin: SettingsAdmin, stranger: SettingsAdmin) -> None:
    admin.world.set("guard_session_hours", "8")
    assert stranger.values() == DEFAULTS
    # The value of this client is not the one the stranger's change is compared with.
    assert outcome(stranger.patch(guard_session_hours=_change(2, 8))) == (409, "setting_changed")
    assert stranger.changed(guard_session_hours=_change(2, 6)) == ["guard_session_hours"]
    assert stranger.values()["guard_session_hours"] == 2
    assert admin.stored() == {"guard_session_hours": 8}
    assert [e.actor_type for e in admin.events()] == ["system"]
    # No field names a client.
    named = stranger.patch(tenant_id=_change(str(admin.world.tenant_id), None))
    assert named.json()["reason"] == "unknown"


def test_only_an_admin_with_an_open_session(entry: Entry) -> None:
    world = entry.world
    admin = SettingsAdmin(world, world.admin_token(), world.admin_id)
    assert admin.values() == DEFAULTS
    assert world.post("/admin/auth/logout", token=admin.token).status_code == 204
    for token, refusal in (
        (None, (401, "not_authenticated")),
        (entry.token, (403, "forbidden")),
        (admin.token, (401, "session_ended")),
    ):
        caller = SettingsAdmin(world, token, world.admin_id)
        assert outcome(caller.get()) == refusal
        assert outcome(caller.patch(guard_session_hours=_change(8, 6))) == refusal
    assert (admin.stored(), admin.events()) == ({}, [])


# the command-line tool


def test_the_command_and_the_screens_share_one_function(
    admin: SettingsAdmin, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    actors: list[Actor] = []
    change_settings = tenant_settings.change_settings

    def spy(*args: Any, **kwargs: Any) -> Any:
        actors.append(kwargs["actor"])
        return change_settings(*args, **kwargs)

    monkeypatch.setattr(tenant_settings, "change_settings", spy)
    world = admin.world
    command = ["set-setting", "--tenant", world.tenant_code, "--name", "guard_session_hours"]
    assert main([*command, "--value", "8"], engine=world.owner_engine) == 0
    assert capsys.readouterr().out == "guard_session_hours: 6 -> 8\n"
    # The admin's page is older than the command.
    assert outcome(admin.patch(guard_session_hours=_change(9, 6))) == (409, "setting_changed")
    assert admin.changed(guard_session_hours=_change(9, 8)) == ["guard_session_hours"]
    # The command overwrites whatever is there.
    assert main([*command, "--value", "10"], engine=world.owner_engine) == 0
    screen = Actor("admin", admin.user_id)
    assert actors == [SYSTEM, screen, screen, SYSTEM]
    assert [e.actor_type for e in admin.events()] == ["system", "admin", "system"]
    assert admin.values()["guard_session_hours"] == 10


def test_no_value_is_logged(
    admin: SettingsAdmin, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    replies = [
        admin.patch(
            allowed_country_codes=_change(["+971", "+91"], ["+91"]),
            approval_expiry_minutes=_change(1234, 30),
        ),
        admin.patch(approval_expiry_minutes=_change(1235, 1236)),
        admin.patch(approval_expiry_minutes=_change(98765, 1234)),
        admin.patch(allowed_country_codes=_change(["+97155"], ["+971", "+91"])),
        admin.patch(zebra=_change("quagga", None)),
        admin.get(),
    ]
    assert [r.status_code for r in replies] == [200, 409, 422, 422, 422, 200]
    printed = capfd.readouterr()
    output = caplog.text + printed.out + printed.err
    # The requests themselves were logged, so the checks below look at something.
    assert "/admin/settings" in output
    for value in ("971", "97155", "1234", "1235", "1236", "98765", "zebra", "quagga"):
        # Whole numbers only: these digits can turn up inside a random ID.
        assert not re.search(rf"\b{value}\b", output)
    # A refused value is not repeated in the reply.
    refused = "".join(r.text for r in replies[2:5])
    for value in ("98765", "97155", "quagga"):
        assert value not in refused
