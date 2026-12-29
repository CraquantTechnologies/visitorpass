"""Client settings: stored values, the set-setting command and its audit events."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.cli import main
from app.db import tenant_session
from app.services.audit import verify_chain
from app.services.tenant_settings import TenantSettings, load_settings
from tests.entry import Entry, outcome
from tests.helpers import World


def _load(world: World) -> TenantSettings:
    with tenant_session(world.tenant_id, engine=world.app_engine) as session:
        return load_settings(session, world.tenant_id)


def _set(world: World, name: str, value: str) -> int:
    args = ["set-setting", "--tenant", world.tenant_code, "--name", name, "--value", value]
    return main(args, engine=world.owner_engine)


def test_defaults(world: World) -> None:
    settings = _load(world)
    assert (settings.otp_at_check_in, settings.otp_at_check_out) == (False, False)
    assert settings.allowed_country_codes == ("+91",)
    assert (settings.approval_expiry_minutes, settings.guard_session_hours) == (30, 6)
    assert world.rows("SELECT settings FROM tenants")[0].settings == {}


def test_every_change_is_audited_with_old_and_new(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    before = len(world.actions())
    assert _set(world, "otp_at_check_in", "true") == 0
    assert capsys.readouterr().out == "otp_at_check_in: false -> true\n"
    assert _set(world, "otp_at_check_out", "true") == 0
    assert _set(world, "allowed_country_codes", "+91, +971") == 0
    assert _set(world, "otp_at_check_in", "false") == 0
    # The same value again changes nothing.
    assert _set(world, "otp_at_check_in", "false") == 0

    settings = _load(world)
    assert (settings.otp_at_check_in, settings.otp_at_check_out) == (False, True)
    assert settings.allowed_country_codes == ("+91", "+971")
    events = world.rows("SELECT * FROM audit_events ORDER BY seq")[before:]
    assert {(e.action, e.actor_type, e.entity_id) for e in events} == {
        ("settings.changed", "system", world.tenant_id)
    }
    assert [e.payload for e in events] == [
        {"setting": "otp_at_check_in", "old_value": False, "new_value": True},
        {"setting": "otp_at_check_out", "old_value": False, "new_value": True},
        {"setting": "allowed_country_codes", "old_value": "91", "new_value": "91.971"},
        {"setting": "otp_at_check_in", "old_value": True, "new_value": False},
    ]
    with tenant_session(world.tenant_id, engine=world.app_engine) as session:
        assert verify_chain(session, world.tenant_id) is None


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("otp_at_check_in", "maybe"),
        ("allowed_country_codes", ""),
        ("allowed_country_codes", "91"),
        ("allowed_country_codes", "+0"),
        ("allowed_country_codes", "+1234"),
        ("allowed_country_codes", "+91,+91"),
        ("allowed_country_codes", ",".join(f"+{n}" for n in range(20, 31))),
        ("approval_expiry_minutes", "4"),
        ("guard_session_hours", "0"),
        ("guard_session_hours", "13"),
        ("guard_session_hours", "6.5"),
        ("guard_session_hours", "six"),
    ],
)
def test_bad_values_change_nothing(
    world: World, capsys: pytest.CaptureFixture[str], name: str, value: str
) -> None:
    before = world.actions()
    assert _set(world, name, value) == 1
    assert "not a valid value" in capsys.readouterr().err
    assert world.actions() == before
    assert _load(world) == TenantSettings()


def test_app_role_can_change_the_settings_and_nothing_else(world: World) -> None:
    def update(change: str) -> None:
        with tenant_session(world.tenant_id, engine=world.app_engine) as session:
            session.execute(text(f"UPDATE tenants SET {change}"))  # noqa: S608

    update("""settings = '{"guard_session_hours": 8}'""")
    assert _load(world).guard_session_hours == 8
    for column in ("name = 'x'", "code = 'xxx'", "status = 'suspended'", "id = id"):
        with pytest.raises(ProgrammingError, match="permission denied"):
            update(column)
    with pytest.raises(ProgrammingError, match="only the owner role may change this setting"):
        update("""settings = settings || '{"plan": "paid"}'""")
    assert world.rows("SELECT settings FROM tenants")[0].settings == {"guard_session_hours": 8}


def test_country_codes_apply_to_guards_and_visitors_at_once(entry: Entry) -> None:
    world, foreign = entry.world, "+971501234567"
    assert outcome(entry.lookup(mobile=foreign)) == (422, "country_code_not_allowed")
    assert outcome(entry.lookup(mobile="12345")) == (422, "mobile_invalid")
    with pytest.raises(ValueError, match="not allowed"):
        world.add_guard(mobile=foreign)

    world.set("allowed_country_codes", "+971,+91")
    assert entry.lookup(mobile=foreign).status_code == 200
    assert world.add_guard(mobile=foreign).mobile == foreign
    # A number typed without a code now takes +971.
    assert entry.visit(mobile="50 123 4567").status_code == 201
    assert world.rows("SELECT mobile FROM visitors")[0].mobile == foreign

    world.set("allowed_country_codes", "+91")
    assert outcome(entry.visit(mobile=foreign)) == (422, "country_code_not_allowed")
