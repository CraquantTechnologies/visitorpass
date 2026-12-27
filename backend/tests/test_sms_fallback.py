"""The common sender: the fallback provider, timeouts, and nothing personal in the log."""

import asyncio
import logging
from typing import Any

import pytest
from pydantic import ValidationError

from app.providers.sms import DeliveryReceipt, SendResult, SmsProviderError
from app.services import sms
from app.services.sms import SmsChain, send_approval_link, send_otp
from app.settings import Settings

MOBILE = "+919812345678"
LINK = "https://app.example/a/#secret-token"


class Provider:
    def __init__(self, name: str, *, error: bool = False, slow: bool = False) -> None:
        self.name, self.error, self.slow = name, error, slow
        self.sent: list[tuple[str, str, dict[str, str]]] = []

    async def send(self, to: str, template: str, params: dict[str, str]) -> SendResult:
        if self.slow:
            await asyncio.sleep(30)
        if self.error:
            raise SmsProviderError(f"refused {to}")
        self.sent.append((to, template, params))
        return SendResult(provider_message_id="1")

    def parse_receipt(self, payload: dict[str, Any]) -> DeliveryReceipt:
        raise NotImplementedError


def _link(*providers: Provider) -> str | None:
    return asyncio.run(send_approval_link(SmsChain(providers), MOBILE, "Plant", LINK))


def test_the_fallback_is_used_only_after_a_failure() -> None:
    first, second = Provider("first"), Provider("second")
    assert _link(first, second) == "first"
    assert first.sent == [(MOBILE, "approval_request", {"site": "Plant", "link": LINK})]
    assert second.sent == []


def test_a_refusal_goes_to_the_fallback(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    second = Provider("second")
    assert _link(Provider("first", error=True), second) == "second"
    assert len(second.sent) == 1
    assert "SMS provider first failed: SmsProviderError" in caplog.text
    assert "9812345678" not in caplog.text and "secret-token" not in caplog.text


def test_a_slow_primary_leaves_the_fallback_its_full_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sms, "SEND_TIMEOUT_SECONDS", 0.05)
    second = Provider("second")
    assert _link(Provider("first", slow=True), second) == "second"
    assert _link(Provider("first", slow=True), Provider("second", slow=True)) is None


def test_both_failing_is_reported() -> None:
    both = (Provider("first", error=True), Provider("second", error=True))
    assert _link(*both) is None
    assert asyncio.run(send_otp(SmsChain(both), MOBILE, "123456")) is False


def test_codes_use_the_same_fallback() -> None:
    second = Provider("second")
    chain = SmsChain((Provider("first", error=True), second))
    assert asyncio.run(send_otp(chain, MOBILE, "123456")) is True
    assert second.sent == [(MOBILE, "otp_entry", {"code": "123456"})]


@pytest.mark.parametrize(
    "url", ["https://app.example/a#x", "https://app.example/a?t=", "http://x y"]
)
def test_the_link_address_must_be_plain(url: str) -> None:
    values = {"app_env": "local", "database_url": "postgresql://x", "approval_link_base_url": url}
    with pytest.raises(ValidationError, match="plain address"):
        keys = {"jwt_secret": "a" * 32, "otp_hmac_key": "b" * 32, "admin_auth_key": "c" * 32}
        Settings.model_validate(values | keys)
