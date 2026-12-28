"""The one mobile number normaliser."""

from pathlib import Path

import pytest

import app
from app.mobile import (
    DEFAULT_COUNTRY_CODES,
    CountryCodeError,
    MobileError,
    last_digits,
    matches_mobile,
    normalise_mobile,
    possible_numbers,
)

INDIA = DEFAULT_COUNTRY_CODES
MIXED = ("+91", "+971", "+1")


@pytest.mark.parametrize(
    "typed",
    [
        "9876543210",
        "98765 43210",
        "98765-43210",
        "09876543210",
        "919876543210",
        "+919876543210",
        "+91 (98765) 43210",
    ],
)
def test_indian_numbers(typed: str) -> None:
    assert normalise_mobile(typed, INDIA) == "+919876543210"


@pytest.mark.parametrize(
    "typed",
    [
        *("", "+", "12345", "5876543210", "987654321", "98765432101", "+915876543210"),
        *("+91987654321", "+9198765432101", "98765x3210", "9876543210+", "९८७६५४३२१०"),
        *("9876543210\x00", "00919876543210"),
    ],
)
def test_invalid_numbers_are_refused_without_repeating_them(typed: str) -> None:
    with pytest.raises(MobileError) as error:
        normalise_mobile(typed, INDIA)
    assert not isinstance(error.value, CountryCodeError)
    assert str(error.value) == "not a mobile number"


def test_other_allowed_codes() -> None:
    assert normalise_mobile("+971 50 123 4567", MIXED) == "+971501234567"
    assert normalise_mobile("+1 415 555 0100", MIXED) == "+14155550100"
    # 8 to 15 digits in total.
    assert normalise_mobile("+97112345", MIXED) == "+97112345"
    assert normalise_mobile("+971123456789012", MIXED) == "+971123456789012"
    for typed in ("+9711234", "+9711234567890123"):
        with pytest.raises(MobileError):
            normalise_mobile(typed, MIXED)


def test_a_code_that_is_not_allowed_is_refused() -> None:
    for typed, allowed in (("+971501234567", INDIA), ("+919876543210", ("+971",))):
        with pytest.raises(CountryCodeError):
            normalise_mobile(typed, allowed)


def test_a_number_without_a_code_takes_the_first_one() -> None:
    assert normalise_mobile("9876543210", ("+91", "+1")) == "+919876543210"
    assert normalise_mobile("9876543210", ("+1", "+91")) == "+19876543210"
    assert normalise_mobile("501234567", ("+971", "+91")) == "+971501234567"
    with pytest.raises(MobileError):
        normalise_mobile("0501234567", ("+971",))


def test_the_longest_matching_code_wins() -> None:
    # Only the +91 rule checks the first digit, so this shows which code was picked.
    assert normalise_mobile("+9112345678", ("+91", "+911")) == "+9112345678"


@pytest.mark.parametrize(
    ("typed", "stored", "same"),
    [
        *((typed, "+919876543210", True) for typed in ("98765 43210", "09876543210")),
        *((typed, "+919876543210", True) for typed in ("919876543210", "+91 98765-43210")),
        ("501234567", "+971501234567", True),
        ("+971501234567", "+971501234567", True),
        ("4155550100", "+14155550100", True),
        # A digit is missing, or the code is another one.
        ("876543210", "+919876543210", False),
        ("71501234567", "+971501234567", False),
        ("+19876543210", "+919876543210", False),
        ("9876543211", "+919876543210", False),
    ],
)
def test_a_stored_number_is_found_whatever_codes_are_allowed(
    typed: str, stored: str, same: bool
) -> None:
    assert matches_mobile(typed, stored) is same
    if same:
        assert stored.endswith(last_digits(typed))


@pytest.mark.parametrize("typed", ["", "+", "abc", "1234"])
def test_too_little_to_search_for(typed: str) -> None:
    with pytest.raises(MobileError):
        last_digits(typed)


def test_nothing_else_hardcodes_the_indian_code() -> None:
    root = Path(app.__file__).parent
    for path in root.rglob("*.py"):
        source = path.read_text()
        if path.name != "mobile.py":
            # Examples in help and comments show a list of codes, never a single default.
            source = source.replace("+91,+971", "").replace('("+91", "+971")', "")
            assert "+91" not in source and r"\+91" not in source, path


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("98765 43210", {"+919876543210"}),
        ("919876543210", {"+919876543210"}),
        ("+919876543210", {"+919876543210"}),
        # The code need not be allowed now, but the number must be a full one.
        ("+971501234567", {"+971501234567"}),
        ("+91987654321", set()),
        ("987654321", set()),
        ("+", set()),
        ("Meera", set()),
        ("", set()),
    ],
)
def test_possible_numbers(typed: str, expected: set[str]) -> None:
    assert possible_numbers(typed, ["+91"]) == expected


def test_possible_numbers_of_two_countries() -> None:
    assert possible_numbers("9876543210", ["+91", "+1"]) == {"+919876543210", "+19876543210"}
