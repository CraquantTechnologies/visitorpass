"""PINs, OTPs, backup codes and tokens never reach logs, the database or error replies."""

import logging

import pytest
from pydantic import ValidationError

from app.settings import Settings
from tests.helpers import World
from tests.test_auth_isolation import TABLES

LONG_A = "a" * 32
LONG_B = "b" * 32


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
    }
    values.update(overrides)
    return Settings.model_validate({k: v for k, v in values.items() if v != "MISSING"})


@pytest.mark.parametrize("name", ["jwt_secret", "otp_hmac_key"])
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
