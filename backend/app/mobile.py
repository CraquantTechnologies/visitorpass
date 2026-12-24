"""The one place that turns a typed mobile number into E.164, for guards and visitors.

Nothing else may assume a country code. Errors never repeat the number.
"""

import re
from collections.abc import Sequence

INDIA = "+91"
DEFAULT_COUNTRY_CODES = (INDIA,)
COUNTRY_CODE_PATTERN = r"\+[1-9][0-9]{0,2}"


class MobileError(ValueError):
    """The number cannot be used."""


class CountryCodeError(MobileError):
    """The number has a country code this client does not accept."""


def normalise_mobile(value: str, allowed_codes: Sequence[str]) -> str:
    """Return the number as E.164, for example +919876543210, or raise MobileError.

    A number that starts with + must have an allowed country code. Without one it takes the
    first allowed code. An Indian number may also be typed with a leading 0 or 91; for any
    other country a number that includes its code needs the +.
    """
    typed = re.sub(r"[\s().-]", "", value)
    if not re.fullmatch(r"\+?[0-9]{1,20}", typed, re.ASCII):
        raise MobileError("not a mobile number")
    if typed.startswith("+"):
        matches = [code for code in allowed_codes if typed.startswith(code)]
        if not matches:
            raise CountryCodeError("this country code is not allowed")
        code = max(matches, key=len)
        national = typed[len(code) :]
    else:
        code = allowed_codes[0]
        national = re.sub(r"^(?:91|0)(?=[0-9]{10}$)", "", typed) if code == INDIA else typed
        if national.startswith("0"):
            raise MobileError("not a mobile number")

    if code == INDIA:
        valid = re.fullmatch(r"[6-9][0-9]{9}", national) is not None
    else:
        valid = 8 <= len(code) - 1 + len(national) <= 15
    if not valid:
        raise MobileError("not a mobile number")
    return code + national
