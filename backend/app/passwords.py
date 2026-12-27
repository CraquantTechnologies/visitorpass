"""The rules for an admin's own password (docs/decisions/0013)."""

import unicodedata

MIN_LENGTH = 12
MAX_LENGTH = 128
_MIN_DIFFERENT = 4
# A shorter login or company code can turn up inside a good password by chance.
_MIN_NAME_LENGTH = 4
_KEYBOARD = ("0123456789" * 13, "abcdefghijklmnopqrstuvwxyz" * 5, "qwertyuiopasdfghjklzxcvbnm" * 5)


def password_problem(password: str, *, tenant_code: str, user_code: str) -> str | None:
    """Why this password is refused, as a code, or None if it is fine."""
    password = unicodedata.normalize("NFKC", password).lower()
    if len(password) < MIN_LENGTH:
        return "too_short"
    if len(password) > MAX_LENGTH:
        return "too_long"
    names = ["visitorpass", *(n for n in (tenant_code, user_code) if len(n) >= _MIN_NAME_LENGTH)]
    if any(name.lower() in password for name in names):
        return "contains_name"
    if len(set(password)) < _MIN_DIFFERENT or any(
        password in row or password in row[::-1] for row in _KEYBOARD
    ):
        return "too_simple"
    return None
