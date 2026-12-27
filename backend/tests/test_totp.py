"""Codes for authenticator apps (RFC 6238) and the rules for an admin's password."""

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from app.passwords import password_problem
from app.security import new_temporary_password
from app.totp import code_at, matching_step, otpauth_uri, secret_text, step_at

SECRET = b"12345678901234567890"
NOW = datetime(2026, 12, 26, 10, 0, 10, tzinfo=UTC)


@pytest.mark.parametrize(
    ("seconds", "code"),
    [
        (59, "287082"),
        (1111111109, "081804"),
        (1111111111, "050471"),
        (1234567890, "005924"),
        (2000000000, "279037"),
        (20000000000, "353130"),
    ],
)
def test_the_values_of_rfc_6238(seconds: int, code: str) -> None:
    """Appendix B, SHA-1. It lists 8 digits; an app shows the last 6."""
    assert code_at(SECRET, step_at(datetime.fromtimestamp(seconds, UTC))) == code


@pytest.mark.parametrize(
    ("offset", "accepted"), [(-2, False), (-1, True), (0, True), (1, True), (2, False)]
)
def test_the_clock_window(offset: int, accepted: bool) -> None:
    step = step_at(NOW) + offset
    found = matching_step(SECRET, code_at(SECRET, step), NOW, None)
    assert found == (step if accepted else None)


def test_a_code_works_once_and_older_ones_stop() -> None:
    now = step_at(NOW)
    assert matching_step(SECRET, code_at(SECRET, now), NOW, now) is None
    assert matching_step(SECRET, code_at(SECRET, now - 1), NOW, now) is None
    assert matching_step(SECRET, code_at(SECRET, now + 1), NOW, now) == now + 1


def test_the_link_for_the_app() -> None:
    uri = urlsplit(otpauth_uri(SECRET, tenant_code="acme", user_code="boss"))
    assert (uri.scheme, uri.netloc, uri.path) == ("otpauth", "totp", "/VisitorPass:boss%40acme")
    assert parse_qs(uri.query) == {
        "secret": [secret_text(SECRET)],
        "issuer": ["VisitorPass"],
        "algorithm": ["SHA1"],
        "digits": ["6"],
        "period": ["30"],
    }
    assert secret_text(SECRET) == "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"


@pytest.mark.parametrize(
    ("password", "problem"),
    [
        ("elevenchars", "too_short"),
        ("twelve chars", None),
        ("x1y2" * 32, None),
        ("x1y2" * 32 + "z", "too_long"),
        ("my VisitorPass 2027", "contains_name"),
        ("ACME-forgings-99", "contains_name"),
        ("i am bigboss today", "contains_name"),
        ("aaaaaaaaaaaaa", "too_simple"),
        ("ababababababab", "too_simple"),
        ("123456789012", "too_simple"),
        ("987654321098", "too_simple"),
        ("abcdefghijklmn", "too_simple"),
        ("qwertyuiopasdf", "too_simple"),
        ("पासवर्ड लंबा है ठीक", None),
    ],
)
def test_password_rules(password: str, problem: str | None) -> None:
    assert password_problem(password, tenant_code="acme", user_code="bigboss") == problem


def test_a_short_login_may_appear_in_a_password() -> None:
    assert password_problem("three green chairs", tenant_code="abc", user_code="hr") is None


def test_temporary_passwords_differ() -> None:
    passwords = {new_temporary_password() for _ in range(50)}
    assert len(passwords) == 50
    assert all(len(p) == 19 and p.count("-") == 3 for p in passwords)
