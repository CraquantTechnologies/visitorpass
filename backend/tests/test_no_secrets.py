"""PINs, OTPs, backup codes and tokens never reach logs, the database or error replies."""

import base64
import logging
import re

import pytest
from pydantic import ValidationError

from app.settings import Settings
from tests.admin import PASSWORD, Admin
from tests.entry import JPEG, NOTE, Entry
from tests.helpers import World, wrong
from tests.register import Register, override_entry, override_exit
from tests.test_admin_isolation import TABLES as ADMIN_TABLES
from tests.test_auth_isolation import TABLES
from tests.test_visit_isolation import TABLES as VISIT_TABLES

LONG_A = "a" * 32
LONG_B = "b" * 32
LONG_C = "c" * 32


def test_no_secret_is_logged_or_stored(world: World, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    backup = world.post(
        f"/admin/users/{world.guard.user_id}/backup-code", token=world.admin_token()
    ).json()["backup_code"]
    pending = world.pending()
    otp = world.sms.last_code
    tokens = world.verify(pending, otp=otp).json()
    tokens2 = world.refresh(tokens["refresh_token"]).json()
    world.sms.fail = True
    pending2 = world.login().json()["pending_token"]
    assert world.verify(pending2, backup_code=backup).status_code == 200
    assert "SMS provider fake failed" in caplog.text

    stored = "\n".join(
        world.rows(f"SELECT string_agg(t::text, ' ') AS s FROM {table} t")[0].s or ""  # noqa: S608
        for table in (*TABLES, "audit_events")
    )
    long_secrets = [backup, backup.replace("-", ""), pending, pending2]
    long_secrets += [t[k] for t in (tokens, tokens2) for k in ("access_token", "refresh_token")]
    for secret in long_secrets:
        assert secret not in caplog.text
        assert secret not in stored
    # Six digits can turn up by chance inside a UUID or a hash, so look for whole values.
    for secret in (world.guard.pin, otp):
        for text in (caplog.text, stored):
            assert f",{secret}," not in text
            assert f'"{secret}"' not in text
            assert f"'{secret}'" not in text
    assert world.guard.mobile not in caplog.text


def test_visitor_entry_logs_nothing_personal(
    entry: Entry, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    world = entry.world
    world.set("otp_at_check_in", "true")
    entry.send()
    codes = [world.sms.last_code, wrong(world.sms.last_code)]
    entry.verify(codes[1])
    tokens = [entry.verify(codes[0]).json()["otp_token"]]
    entry.lookup(tokens[0])
    assert entry.visit(otp_token=tokens[0]).status_code == 201
    entry.everyone_leaves()
    world.sms.fail = True
    entry.send()
    entry.send()
    tokens.append(entry.override().json()["otp_token"])
    body = entry.body(otp_token=tokens[1], id_type="pan", id_last4="391k")
    assert entry.post_visit(body).status_code == 201
    # Refused requests must not echo what was typed either.
    replies = [
        entry.post_visit(body | {"visitor_type": entry.mobile}).text,
        entry.post_visit(body | {"id_last4": "391k-"}).text,
        entry.lookup(mobile=entry.mobile + "x").text,
        entry.send(entry.mobile * 5).text,
    ]
    assert "SMS provider fake failed" in caplog.text

    printed = capfd.readouterr()
    output = "\n".join([caplog.text, printed.out, printed.err, *replies])
    assert entry.mobile.removeprefix("+91") not in output
    photo = [JPEG.decode("latin1")[4:-2], base64.b64encode(JPEG).decode()[:40]]
    for secret in (
        *tokens,
        *photo,
        "Meera Nair",
        "Nair Tools",
        "Quarterly service",
        NOTE,
        "391K",
        "391k",
    ):
        assert secret not in output
    # Six digits can turn up by chance inside a UUID, so look for whole values.
    for code in codes:
        assert not re.search(rf"(?<![0-9a-f]){code}(?![0-9a-f])", caplog.text)

    stored = "\n".join(
        world.rows(f"SELECT string_agg(t::text, ' ') AS s FROM {table} t")[0].s or ""  # noqa: S608
        for table in (*TABLES, *VISIT_TABLES, "audit_events")
    )
    for token in tokens:
        assert token not in stored
    for code in codes:
        assert f",{code}," not in stored


def test_the_register_logs_and_audits_nothing_personal(
    entry: Entry, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    world = entry.world
    visit_id = entry.visit().json()["id"]
    register = Register.begin(world)
    national = entry.mobile.removeprefix("+91")
    for search in ("Meera", national[-4:], entry.mobile, national):
        assert register.ids(search=search) == [visit_id]
        assert len(register.table(search=search)) == 1
    register.detail(visit_id)
    assert register.photo(visit_id).status_code == 200
    # Refused searches must not echo what was typed.
    replies = [
        register.search(search=national + "\x00").text,
        register.search(search=national * 11).text,
        register.search(search=national[:-1], date_from=None, date_to=None).text,
        register.export(search=national, date_from=None).text,
    ]
    printed = capfd.readouterr()
    audited = world.rows("SELECT string_agg(t::text, ' ') AS s FROM audit_events t")[0].s
    for place in (caplog.text, printed.out, printed.err, audited, *replies):
        for secret in (national[:-1], "Meera", "Nair Tools", "Quarterly service"):
            assert secret not in place


def test_the_audit_screen_shows_and_logs_nothing_personal(
    entry: Entry, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    world = entry.world
    override_exit(entry, override_entry(entry))
    register = Register.begin(world)
    national = entry.mobile.removeprefix("+91")
    register.reported("overrides")
    register.reported("approvals")
    register.dashboard()
    replies = [register.audit(limit=100).text, register.audit_export().text]
    for search in ("Test Guard", "Zulekha", national):
        register.events(search=search)
        register.audit_table(search=search)
    # Refused searches must not echo what was typed.
    replies.append(register.audit(search="Zulekha\x00").text)
    replies.append(register.audit_export(search="Zulekha" * 20).text)
    register.verified()
    printed = capfd.readouterr()
    audited = world.rows("SELECT string_agg(t::text, ' ') AS s FROM audit_events t")[0].s
    everywhere = (caplog.text, printed.out, printed.err, audited)
    for place in (*everywhere, *replies):
        for secret in (national, "Zulekha", "Meera", "Nair Tools", NOTE, world.guard.mobile[3:]):
            assert secret not in place
    # The names of who acted are looked up, never stored or logged.
    for place in everywhere:
        assert "Test Guard" not in place


def test_admin_sign_in_leaves_no_secret(world: World, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    admin = Admin.begin(world)
    temporary = admin.password
    pending = [admin.pending()]
    pending.append(admin.set_password(pending[0]).json()["pending_token"])
    started = admin.post("totp/start", {"pending_token": pending[1]}).json()
    admin.secret = base64.b32decode(started["secret"])
    code = admin.code()
    confirmed = admin.confirm(started["pending_token"]).json()
    tokens = [admin.finish(confirmed["pending_token"]).json()]
    tokens.append(admin.refresh(tokens[0]["refresh_token"]).json())
    last = admin.pending()
    recovery = admin.recovery_codes[0]
    replies = [
        admin.login("not the password").text,
        admin.verify(last, recovery_code="WRONG-CODE").text,
        admin.verify(last, code="12345x").text,
        admin.post("password", {"pending_token": last, "new_password": PASSWORD * 20}).text,
    ]
    tokens.append(admin.verify(last, recovery_code=recovery).json())

    stored = "\n".join(
        world.rows(f"SELECT string_agg(t::text, ' ') AS s FROM {table} t")[0].s or ""  # noqa: S608
        for table in (*TABLES, *ADMIN_TABLES, "audit_events")
    )
    secrets = [temporary, PASSWORD, started["secret"], started["otpauth_uri"], *pending, last]
    secrets += [started["pending_token"], confirmed["pending_token"]]
    # bytea columns print as hex
    secrets += [admin.secret.hex(), *admin.recovery_codes]
    secrets += [c.replace("-", "") for c in admin.recovery_codes]
    secrets += [t[k] for t in tokens for k in ("access_token", "refresh_token")]
    for secret in secrets:
        for place in (caplog.text, stored, *replies):
            assert secret not in place
    # Six digits can turn up by chance inside a UUID or a hash, so look for whole values.
    for place in (caplog.text, stored):
        assert not re.search(rf"(?<![0-9a-f]){code}(?![0-9a-f])", place)
    assert "12345x" not in "".join(replies)


def test_validation_error_does_not_echo_the_pin(world: World) -> None:
    response = world.login(pin="98765x")
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert response.json()["errors"][0]["loc"] == ["body", "pin"]
    assert "98765x" not in response.text


def _settings(**overrides: str) -> Settings:
    values = {
        "app_env": "local",
        "database_url": "postgresql://x",
        "jwt_secret": LONG_A,
        "otp_hmac_key": LONG_B,
        "admin_auth_key": LONG_C,
    }
    values.update(overrides)
    return Settings.model_validate({k: v for k, v in values.items() if v != "MISSING"})


@pytest.mark.parametrize("name", ["jwt_secret", "otp_hmac_key", "admin_auth_key"])
@pytest.mark.parametrize("value", ["MISSING", "", "x" * 31])
def test_settings_refuse_a_missing_or_short_secret(name: str, value: str) -> None:
    _settings()
    with pytest.raises(ValidationError) as error:
        _settings(**{name: value})
    assert name in str(error.value)
    assert "x" * 31 not in str(error.value)


def test_local_only_settings_are_refused_elsewhere() -> None:
    placeholder = "placeholder-" + "x" * 32
    _settings(jwt_secret=placeholder)
    with pytest.raises(ValidationError, match="placeholder"):
        _settings(app_env="production", jwt_secret=placeholder)
    with pytest.raises(ValidationError, match="console"):
        _settings(app_env="production")
    with pytest.raises(ValidationError, match="must be different"):
        _settings(otp_hmac_key=LONG_A)
    with pytest.raises(ValidationError, match="must be different"):
        _settings(admin_auth_key=LONG_B)
    with pytest.raises(ValidationError, match="placeholder"):
        _settings(app_env="production", admin_auth_key=placeholder)
