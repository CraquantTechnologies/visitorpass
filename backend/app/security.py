"""PIN and password hashing, keyed digests, one-time codes and signed tokens.

See docs/decisions/0007 (guards) and 0013 (admins).
Nothing here logs. Never put a PIN, password, code or token in a log line or an exception.
"""

import hashlib
import hmac
import secrets
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Annotated, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from app.settings import get_settings

# No 0, O, 1, I or L, which look alike when read out or written down.
BACKUP_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
BACKUP_CODE_LENGTH = 10
TEMPORARY_PASSWORD_LENGTH = 16
TOTP_SECRET_BYTES = 20

_ALGORITHM = "HS256"
_ISSUER = "visitorpass"
_hasher = PasswordHasher()


def utcnow() -> datetime:
    return datetime.now(UTC)


# PINs


def new_pin() -> str:
    return f"{secrets.randbelow(10**6):06d}"


def hash_pin(pin: str) -> str:
    return _hasher.hash(pin)


@lru_cache
def _dummy_hash() -> str:
    return _hasher.hash(secrets.token_hex(16))


def verify_pin(pin_hash: str | None, pin: str) -> bool:
    """Check a PIN. With no hash, do the same work anyway, so timing does not tell."""
    try:
        _hasher.verify(pin_hash or _dummy_hash(), pin)
    except VerifyMismatchError:
        return False
    return pin_hash is not None


# Admin passwords, hashed like PINs


def _in_groups(raw: str) -> str:
    return "-".join(raw[i : i + 4] for i in range(0, len(raw), 4))


def _random_code(length: int) -> str:
    return _in_groups("".join(secrets.choice(BACKUP_CODE_ALPHABET) for _ in range(length)))


def new_temporary_password() -> str:
    """To be typed as shown, hyphens included."""
    return _random_code(TEMPORARY_PASSWORD_LENGTH)


def _normalised_password(password: str) -> str:
    # Keyboards can send the same letter in different Unicode forms.
    return unicodedata.normalize("NFKC", password)


def hash_password(password: str) -> str:
    return _hasher.hash(_normalised_password(password))


def verify_password(password_hash: str | None, password: str) -> bool:
    """Check a password. With no hash, do the same work anyway, so timing does not tell."""
    return verify_pin(password_hash, _normalised_password(password))


# One-time codes, stored only as an HMAC


def _keyed_digest(*parts: str) -> bytes:
    key = get_settings().otp_hmac_key.get_secret_value().encode()
    return hmac.new(key, "\x1f".join(parts).encode(), hashlib.sha256).digest()


def new_otp() -> str:
    return f"{secrets.randbelow(10**6):06d}"


def otp_digest(challenge_id: uuid.UUID, code: str) -> bytes:
    return _keyed_digest("otp", str(challenge_id), code)


def new_backup_code() -> str:
    """A code in display form, for example K7M2-9QXD-4F."""
    return _random_code(BACKUP_CODE_LENGTH)


def backup_code_digest(tenant_id: uuid.UUID, user_id: uuid.UUID, code: str) -> bytes:
    """Digest of a code as typed: case, spaces and hyphens do not matter."""
    return _keyed_digest("backup_code", str(tenant_id), str(user_id), _typed_code(code))


def _typed_code(code: str) -> str:
    return code.upper().replace("-", "").replace(" ", "")


def _admin_digest(*parts: str) -> bytes:
    key = get_settings().admin_auth_key.get_secret_value().encode()
    return hmac.new(key, "\x1f".join(parts).encode(), hashlib.sha256).digest()


def new_recovery_code() -> str:
    """An admin's recovery code, in the form of a guard's backup code."""
    return new_backup_code()


def recovery_code_digest(tenant_id: uuid.UUID, user_id: uuid.UUID, code: str) -> bytes:
    return _admin_digest("recovery_code", str(tenant_id), str(user_id), _typed_code(code))


def totp_secret(tenant_id: uuid.UUID, user_id: uuid.UUID, setup_id: uuid.UUID) -> bytes:
    """The authenticator secret of one set-up. It is computed each time and never stored."""
    digest = _admin_digest("totp", str(tenant_id), str(user_id), str(setup_id))
    return digest[:TOTP_SECRET_BYTES]


def request_digest(action: str, body: str) -> bytes:
    """Digest of a request body. Keyed, because the body holds names and part of an ID number."""
    return _keyed_digest("request", action, body)


def digests_match(a: bytes, b: bytes) -> bool:
    return hmac.compare_digest(a, b)


def token_hash(token: str) -> bytes:
    """Refresh tokens hold 122 random bits and host links 128, so a plain hash is enough to
    store them safely."""
    return hashlib.sha256(token.encode()).digest()


def new_link_token() -> str:
    """The secret in a host's link: 128 random bits in 22 characters, to keep the SMS short."""
    return secrets.token_urlsafe(16)


# Tokens. The tenant always comes from one of these, never from a request field.

Scope = Literal["full", "pin_change"]

# How long a verification of the audit chain can wait between two steps.
_AUDIT_POSITION_LIFE = timedelta(hours=1)


class PendingClaims(BaseModel):
    """PIN accepted; good only for sending and checking the OTP."""

    typ: Literal["pending"] = "pending"
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    device_uid: uuid.UUID


class AdminPendingClaims(BaseModel):
    """An admin's password accepted; good only for the remaining steps of signing in.

    password_set_at ties it to that password. setup_id and setup_checked say which authenticator
    set-up this browser started, and whether its first code was right.
    """

    typ: Literal["admin_pending"] = "admin_pending"
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    password_set_at: datetime
    setup_id: uuid.UUID | None = None
    setup_checked: bool = False


class AccessClaims(BaseModel):
    typ: Literal["access"] = "access"
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    role: Literal["guard", "admin"]
    # pin_change allows only changing the PIN and signing out.
    scope: Scope = "full"
    family_id: uuid.UUID | None = None


class VisitorOtpClaims(BaseModel):
    """A verified or overridden visitor OTP, good for one visit entered by this guard.

    It points to the challenge and never holds the mobile, because a token can be decoded.
    """

    typ: Literal["visitor_otp"] = "visitor_otp"
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    challenge_id: uuid.UUID
    overridden: bool


class RefreshClaims(BaseModel):
    typ: Literal["refresh"] = "refresh"
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    jti: uuid.UUID


class AuditPositionClaims(BaseModel):
    """Where an admin's verification of the audit chain goes on.

    Signed, so that nobody can skip events and still have a complete check written to the trail.
    """

    typ: Literal["audit_position"] = "audit_position"
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    next_seq: int
    # The hash of the event before next_seq, in hex.
    prev_hash: str
    # The newest event when the verification started. Later ones are left to the next one.
    until: int


Claims = (
    PendingClaims
    | AdminPendingClaims
    | AccessClaims
    | RefreshClaims
    | VisitorOtpClaims
    | AuditPositionClaims
)
_claims_adapter: TypeAdapter[Claims] = TypeAdapter(Annotated[Claims, Field(discriminator="typ")])


def encode_token(claims: Claims, expires_at: datetime) -> str:
    payload = claims.model_dump(mode="json")
    payload |= {"iss": _ISSUER, "iat": utcnow(), "exp": expires_at}
    key = get_settings().jwt_secret.get_secret_value()
    return jwt.encode(payload, key, algorithm=_ALGORITHM)


def decode_token[
    C: (
        PendingClaims,
        AdminPendingClaims,
        AccessClaims,
        RefreshClaims,
        VisitorOtpClaims,
        AuditPositionClaims,
    )
](kind: type[C], token: str) -> C | None:
    """Return the claims if the token is genuine, unexpired and of this kind."""
    try:
        payload = jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            algorithms=[_ALGORITHM],
            issuer=_ISSUER,
            options={"require": ["exp", "iat", "iss"]},
        )
        claims = _claims_adapter.validate_python(payload)
    except (jwt.InvalidTokenError, ValidationError):
        return None
    return claims if isinstance(claims, kind) else None


def new_pending_token(claims: PendingClaims) -> str:
    minutes = get_settings().pending_token_minutes
    return encode_token(claims, utcnow() + timedelta(minutes=minutes))


def new_admin_pending_token(claims: AdminPendingClaims) -> str:
    minutes = get_settings().admin_pending_token_minutes
    return encode_token(claims, utcnow() + timedelta(minutes=minutes))


def new_visitor_otp_token(claims: VisitorOtpClaims) -> str:
    minutes = get_settings().visitor_otp_token_minutes
    return encode_token(claims, utcnow() + timedelta(minutes=minutes))


def new_audit_position(claims: AuditPositionClaims) -> str:
    return encode_token(claims, utcnow() + _AUDIT_POSITION_LIFE)


def new_access_token(claims: AccessClaims, *, session_ends: datetime | None = None) -> str:
    """An access token never outlives its session."""
    expires_at = utcnow() + timedelta(minutes=get_settings().access_token_minutes)
    return encode_token(claims, min(expires_at, session_ends or expires_at))
