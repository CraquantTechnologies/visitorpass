"""The one place that turns a typed mobile number into E.164, for guards and visitors.

Nothing else may assume a country code. Errors never repeat the number.
"""

import re
from collections.abc import Sequence

INDIA = "+91"
DEFAULT_COUNTRY_CODES = (INDIA,)
COUNTRY_CODE_PATTERN = r"\+[1-9][0-9]{0,2}"
# Splits a stored number into its country code and the rest. No code is the start of another
# (ITU E.164): the ones that are not 1 or 2 digits, listed here, have 3.
_STORED = re.compile(
    r"(\+(?:1|7|2[07]|3[0-469]|4[013-9]|5[1-8]|6[0-6]|8[1246]|9[0-58]|[0-9]{3}))([0-9]+)"
)
# The shortest number worth looking for among the visitors inside.
_MIN_DIGITS = 5


class MobileError(ValueError):
    """The number cannot be used."""


class CountryCodeError(MobileError):
    """The number has a country code this client does not accept."""


def _clean(value: str) -> str:
    typed = re.sub(r"[\s().-]", "", value)
    if not re.fullmatch(r"\+?[0-9]{1,20}", typed, re.ASCII):
        raise MobileError("not a mobile number")
    return typed


def _indian_national(typed: str) -> str:
    """Drop the leading 0 or 91 an Indian number may be typed with."""
    return re.sub(r"^(?:91|0)(?=[0-9]{10}$)", "", typed)


def last_digits(value: str) -> str:
    """The end of a typed number, to narrow a search. Raises MobileError if it is no number."""
    typed = _clean(value).removeprefix("+")
    if len(typed) < _MIN_DIGITS:
        raise MobileError("not a mobile number")
    return typed[-_MIN_DIGITS:]


def matches_mobile(value: str, stored: str) -> bool:
    """Whether a typed number can be this stored one, or raise MobileError.

    It does not ask which country codes the client accepts now: a visitor who is inside must be
    found after their code was removed. Without a + the code is unknown, so numbers from two
    countries can both match.
    """
    typed = _clean(value)
    if typed.startswith("+"):
        return typed == stored
    parts = _STORED.fullmatch(stored)
    if parts is None:
        return False
    code, national = parts.groups()
    return national == (_indian_national(typed) if code == INDIA else typed)


def possible_numbers(value: str, allowed_codes: Sequence[str]) -> set[str]:
    """The stored numbers a typed one can be, for a search. Empty if it is no full number.

    With a + the country code need not be allowed now: old visits keep their numbers.
    """
    try:
        typed = _clean(value)
    except MobileError:
        return set()
    if typed.startswith("+"):
        parts = _STORED.fullmatch(typed)
        allowed_codes = [parts[1]] if parts else []
    found = set()
    for code in allowed_codes:
        try:
            found.add(normalise_mobile(typed, [code]))
        except MobileError:
            continue
    return found


def normalise_mobile(value: str, allowed_codes: Sequence[str]) -> str:
    """Return the number as E.164, for example +919876543210, or raise MobileError.

    A number that starts with + must have an allowed country code. Without one it takes the
    first allowed code. An Indian number may also be typed with a leading 0 or 91; for any
    other country a number that includes its code needs the +.
    """
    typed = _clean(value)
    if typed.startswith("+"):
        matches = [code for code in allowed_codes if typed.startswith(code)]
        if not matches:
            raise CountryCodeError("this country code is not allowed")
        code = max(matches, key=len)
        national = typed[len(code) :]
    else:
        code = allowed_codes[0]
        national = _indian_national(typed) if code == INDIA else typed
        if national.startswith("0"):
            raise MobileError("not a mobile number")

    if code == INDIA:
        valid = re.fullmatch(r"[6-9][0-9]{9}", national) is not None
    else:
        valid = 8 <= len(code) - 1 + len(national) <= 15
    if not valid:
        raise MobileError("not a mobile number")
    return code + national


def indian_digits(stored: str) -> str | None:
    """The 10 digits of a stored Indian number, or None for any other country."""
    national = stored.removeprefix(INDIA)
    return national if national != stored else None
