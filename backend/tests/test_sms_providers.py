"""The MSG91 and Fast2SMS adapters on a fake transport: no network and no real key."""

import asyncio
import json
import logging
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from app.providers.sms import SmsProvider, SmsProviderError
from app.providers.sms_console import ConsoleSmsProvider
from app.providers.sms_fast2sms import Fast2SmsProvider, Fast2SmsTemplate
from app.providers.sms_msg91 import Msg91Provider
from app.services import sms
from app.services.sms import SmsChain, send_approval_link, send_otp, sms_route
from app.settings import Settings

INDIAN, FOREIGN = "+919812345678", "+971501234567"
KEY = "fake-provider-key"
LINK = "https://app.example/a/#secret-token"
PARAMS = {"link": LINK, "site": "Plant | North"}

MSG91_OK = {"type": "success", "message": "5e1e93cad6fc054d8e759a5b"}
FAST2SMS_OK = {"return": True, "request_id": "lwdtp7cjyqxvfe9", "message": ["Message sent"]}

Handler = Callable[[httpx.Request], httpx.Response]


class Fake:
    """Answers every request the same way and keeps the requests."""

    def __init__(self, answer: httpx.Response | Exception) -> None:
        self.answer = answer
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def _msg91(handler: Handler, sender_id: str | None = None) -> Msg91Provider:
    return Msg91Provider(
        auth_key=KEY,
        sender_id=sender_id,
        templates={"otp_entry": "tpl-otp", "approval_request": "tpl-link"},
        transport=httpx.MockTransport(handler),
    )


def _fast2sms(handler: Handler) -> Fast2SmsProvider:
    return Fast2SmsProvider(
        api_key=KEY,
        sender_id="FAKEID",
        templates={
            "otp_entry": Fast2SmsTemplate(111111, ("code",)),
            "approval_request": Fast2SmsTemplate(222222, ("site", "link")),
        },
        transport=httpx.MockTransport(handler),
    )


MAKERS: dict[str, Callable[[Handler], SmsProvider]] = {"msg91": _msg91, "fast2sms": _fast2sms}


def _send(provider: SmsProvider, to: str = INDIAN) -> str:
    return asyncio.run(provider.send(to, "approval_request", PARAMS)).provider_message_id


# Requests


def test_msg91_request() -> None:
    fake = Fake(httpx.Response(200, json=MSG91_OK))
    assert _send(_msg91(fake)) == MSG91_OK["message"]
    request = fake.requests[0]
    assert (request.method, str(request.url)) == (
        "POST",
        "https://control.msg91.com/api/v5/flow",
    )
    assert request.headers["authkey"] == KEY
    assert request.headers["content-type"] == "application/json"
    assert json.loads(request.content) == {
        "template_id": "tpl-link",
        "short_url": "0",
        "recipients": [{"mobiles": "919812345678", "site": "Plant | North", "link": LINK}],
    }


def test_msg91_sender_and_foreign_numbers() -> None:
    fake = Fake(httpx.Response(200, json=MSG91_OK))
    _send(_msg91(fake, sender_id="FAKEID"), FOREIGN)
    body = json.loads(fake.requests[0].content)
    assert body["sender"] == "FAKEID"
    assert body["recipients"][0]["mobiles"] == "971501234567"


def test_fast2sms_request() -> None:
    fake = Fake(httpx.Response(200, json=FAST2SMS_OK))
    assert _send(_fast2sms(fake)) == FAST2SMS_OK["request_id"]
    request = fake.requests[0]
    assert (request.method, str(request.url)) == ("POST", "https://www.fast2sms.com/dev/bulkV2")
    assert request.headers["authorization"] == KEY
    assert request.headers["content-type"] == "application/json"
    # In the order of the template, and a separator inside a value cannot shift the others.
    assert json.loads(request.content) == {
        "route": "dlt",
        "sender_id": "FAKEID",
        "message": 222222,
        "variables_values": f"Plant   North|{LINK}",
        "numbers": "9812345678",
    }


def test_fast2sms_refuses_foreign_numbers_before_sending() -> None:
    fake = Fake(httpx.Response(200, json=FAST2SMS_OK))
    with pytest.raises(SmsProviderError) as error:
        _send(_fast2sms(fake), FOREIGN)
    assert fake.requests == []
    assert "501234567" not in str(error.value)


# Failures

UNREADABLE = [
    httpx.Response(200, text="<html>ok</html>"),
    httpx.Response(200, content=b"\xff\xfe\x00"),
    httpx.Response(200),
    httpx.Response(200, json=["success"]),
    httpx.Response(302, headers={"location": "https://elsewhere.example"}),
    httpx.ConnectError("no route"),
    httpx.ReadTimeout("slow"),
]


@pytest.mark.parametrize(
    ("name", "answer"),
    [
        *(("msg91", answer) for answer in UNREADABLE),
        ("msg91", httpx.Response(200, json={"type": "error", "message": INDIAN})),
        ("msg91", httpx.Response(200, json={"message": "x"})),
        ("msg91", httpx.Response(201, json=MSG91_OK)),
        ("msg91", httpx.Response(401, json=MSG91_OK)),
        ("msg91", httpx.Response(500, json=MSG91_OK)),
        *(("fast2sms", answer) for answer in UNREADABLE),
        ("fast2sms", httpx.Response(200, json={"return": False, "message": INDIAN})),
        ("fast2sms", httpx.Response(200, json={"return": "true"})),
        ("fast2sms", httpx.Response(200, json={"request_id": "x"})),
        ("fast2sms", httpx.Response(400, json=FAST2SMS_OK)),
        ("fast2sms", httpx.Response(401, json=FAST2SMS_OK)),
        ("fast2sms", httpx.Response(403, json=FAST2SMS_OK)),
    ],
)
def test_everything_but_the_documented_success_is_a_failure(
    name: str, answer: httpx.Response | Exception
) -> None:
    fake = Fake(answer)
    with pytest.raises(SmsProviderError) as error:
        _send(MAKERS[name](fake))
    # Tried once: a redirect is not followed and nothing is repeated.
    assert len(fake.requests) == 1
    for secret in ("9812345678", "secret-token", KEY):
        assert secret not in str(error.value)
    assert error.value.__cause__ is None


@pytest.mark.parametrize("name", ["msg91", "fast2sms"])
def test_a_provider_that_hangs_goes_to_the_other(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sms, "SEND_TIMEOUT_SECONDS", 0.1)

    async def hang(_: httpx.Request) -> httpx.Response:
        await asyncio.sleep(30)
        raise AssertionError("never gets here")

    other = "fast2sms" if name == "msg91" else "msg91"
    fake = Fake(httpx.Response(200, json=MSG91_OK | FAST2SMS_OK))
    chain = SmsChain((MAKERS[name](hang), MAKERS[other](fake)))  # type: ignore[arg-type]
    assert asyncio.run(send_approval_link(chain, INDIAN, "Plant", LINK)) == other
    assert len(fake.requests) == 1


def test_no_backup_for_foreign_numbers() -> None:
    down, unused = Fake(httpx.Response(500)), Fake(httpx.Response(200, json=FAST2SMS_OK))
    chain = SmsChain((_msg91(down), _fast2sms(unused)))
    assert asyncio.run(send_approval_link(chain, FOREIGN, "Plant", LINK)) is None
    assert unused.requests == []


def test_nothing_secret_is_logged(
    caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    good = Fake(httpx.Response(200, json=MSG91_OK | FAST2SMS_OK))
    echo = Fake(httpx.Response(400, json={"message": f"{INDIAN} {LINK} {KEY}"}))
    for chain in (
        SmsChain((_msg91(good),)),
        SmsChain((_msg91(echo), _fast2sms(good))),
        SmsChain((_fast2sms(echo), _msg91(echo))),
        SmsChain((_fast2sms(Fake(httpx.ReadTimeout(INDIAN))),)),
    ):
        for to in (INDIAN, FOREIGN):
            asyncio.run(send_approval_link(chain, to, "Plant", LINK))
            asyncio.run(send_otp(chain, to, "493817"))
    printed = capfd.readouterr()
    output = caplog.text + printed.out + printed.err
    # Both httpx and our own sender did log.
    assert "api/v5/flow" in output and "SMS provider fast2sms failed" in output
    for secret in ("9812345678", "501234567", "secret-token", "493817", KEY):
        assert secret not in output


# Settings

MSG91 = {
    "msg91_auth_key": KEY,
    "msg91_template_otp_entry": "tpl-otp",
    "msg91_template_approval_request": "tpl-link",
}
FAST2SMS = {
    "fast2sms_api_key": KEY,
    "fast2sms_sender_id": "FAKEID",
    "fast2sms_message_otp_entry": "111111",
    "fast2sms_message_approval_request": "222222",
}


def _settings(**values: Any) -> Settings:
    base = {"app_env": "local", "database_url": "postgresql://x"}
    return Settings.model_validate(
        base
        | {"jwt_secret": "a" * 32, "otp_hmac_key": "b" * 32, "admin_auth_key": "c" * 32}
        | values
    )


def test_the_settings_pick_the_providers() -> None:
    assert isinstance(sms_route(_settings()), ConsoleSmsProvider)
    assert isinstance(sms_route(_settings(sms_backend="msg91", **MSG91)), Msg91Provider)
    assert isinstance(sms_route(_settings(sms_backend="fast2sms", **FAST2SMS)), Fast2SmsProvider)
    both = _settings(sms_backend="msg91", sms_fallback_backend="fast2sms", **MSG91, **FAST2SMS)
    route = sms_route(both)
    assert isinstance(route, SmsChain)
    assert [p.name for p in route.providers] == ["msg91", "fast2sms"]
    assert KEY not in repr(both)


@pytest.mark.parametrize("name", [*MSG91, *FAST2SMS])
def test_a_provider_without_its_keys_is_refused(name: str) -> None:
    values: dict[str, str] = MSG91 | FAST2SMS
    del values[name]
    for primary, fallback in (("msg91", "fast2sms"), ("fast2sms", "msg91")):
        with pytest.raises(ValidationError, match=name.upper()) as error:
            _settings(sms_backend=primary, sms_fallback_backend=fallback, **values)
        assert KEY not in str(error.value)


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"sms_fallback_backend": "msg91", **MSG91}, "another real provider"),
        ({"sms_backend": "msg91", "sms_fallback_backend": "msg91", **MSG91}, "another real"),
        ({"sms_backend": "msg91", **MSG91, "sms_fallback_backend": "console"}, "sms_fallback"),
        ({"sms_backend": "carrier-pigeon"}, "sms_backend"),
        ({"msg91_auth_key": ""}, "plain characters"),
        ({"msg91_auth_key": "two\nlines"}, "plain characters"),
        ({"fast2sms_message_otp_entry": "abc"}, "fast2sms_message_otp_entry"),
        ({"sms_text_otp_entry": "no value"}, "SMS_TEXT_OTP_ENTRY"),
        ({"sms_text_approval_request": "{site} {link} {mobile}"}, "SMS_TEXT_APPROVAL_REQUEST"),
        ({"sms_text_approval_request": "{link} {site"}, "expected '}'"),
    ],
)
def test_other_bad_settings(values: dict[str, str], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        _settings(**values)


def test_the_console_is_still_for_local_use_only() -> None:
    with pytest.raises(ValidationError, match="SMS_BACKEND=console"):
        _settings(app_env="production")
    # With a real provider the next local-only rule is the one that stops it.
    with pytest.raises(ValidationError, match="PHOTO_BACKEND"):
        _settings(app_env="production", sms_backend="msg91", **MSG91)


def test_the_console_prints_the_text(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    route = sms_route(_settings())
    assert asyncio.run(send_approval_link(route, INDIAN, "Plant", LINK)) == "console"
    assert asyncio.run(send_otp(route, INDIAN, "493817")) is True
    assert capsys.readouterr().out == (
        f"[sms to {INDIAN}] A visitor is waiting for you at Plant. Approve or reject: {LINK}\n"
        f"[sms to {INDIAN}] Your VisitorPass code is 493817. Do not share it.\n"
    )
    assert "secret-token" not in caplog.text and "493817" not in caplog.text
