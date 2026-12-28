"""Visitor OTPs at the gate: send, verify, and the guard's override (docs/decisions/0009 and 0011).

Each function runs one transaction and returns its result or a Refusal, as in app.services.auth.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import Engine, func, or_, select
from sqlalchemy.orm import Session

from app.db import tenant_session
from app.errors import Refusal
from app.models import OtpChallenge, User
from app.security import (
    AccessClaims,
    VisitorOtpClaims,
    decode_token,
    new_visitor_otp_token,
    utcnow,
)
from app.services.guards import SESSION_ENDED, audit, lock_signed_in_guard
from app.services.open_visits import resolve_open_mobile
from app.services.otp import (
    VISITOR_CHECK_IN,
    VISITOR_CHECK_OUT,
    OtpMessage,
    check_challenge,
    issue_otp,
)
from app.services.sessions import session_device
from app.services.tenant_settings import load_settings, resolve_mobile
from app.settings import get_settings

OverrideReason = Literal["sms_not_received", "phone_off_or_no_signal", "other"]
Purpose = Literal["check_in", "check_out"]

OTP_REQUIRED = Refusal(403, "otp_required")
OTP_TOKEN_INVALID = Refusal(403, "otp_token_invalid")

RATE_LIMITED = Refusal(429, "visitor_otp_rate_limited")
OTP_NOT_REQUIRED = Refusal(409, "otp_not_required")
OVERRIDE_TOO_EARLY = Refusal(409, "override_too_early")

# Not 401: a visitor's wrong code says nothing about the guard's own session.
FAILURES = {
    "wrong_code": Refusal(400, "visitor_otp_invalid"),
    "expired": Refusal(400, "visitor_otp_expired"),
    "too_many_attempts": Refusal(400, "visitor_otp_too_many_attempts"),
}
_CHALLENGE: dict[Purpose, str] = {"check_in": VISITOR_CHECK_IN, "check_out": VISITOR_CHECK_OUT}
# Tells a visitor's OTP from a guard's, and an exit from an entry, in the audit trail.
_METHOD: dict[Purpose, str] = {"check_in": "visitor_sms", "check_out": "visitor_sms_check_out"}


@dataclass(frozen=True)
class _Gate:
    """The guard, the phone they are signed in on, and the visitor's normalised mobile."""

    user: User
    device_uid: uuid.UUID
    mobile: str = field(repr=False)
    purpose: Purpose


def _gate(
    session: Session, claims: AccessClaims, typed: str, now: datetime, purpose: Purpose
) -> _Gate | Refusal:
    user = lock_signed_in_guard(session, claims)
    if user is None:
        return SESSION_ENDED
    device_uid = session_device(session, user.id, claims.family_id, now)
    if device_uid is None:
        return SESSION_ENDED
    if purpose == "check_out":
        # Only someone who is inside gets an OTP to leave.
        mobile = resolve_open_mobile(session, user, typed)
    else:
        mobile = resolve_mobile(session, claims.tenant_id, typed)
    if isinstance(mobile, Refusal):
        return mobile
    return _Gate(user, device_uid, mobile, purpose)


def _newest(session: Session, gate: _Gate) -> OtpChallenge | None:
    """The newest challenge for this visitor on this phone, locked: guards can share a phone."""
    return session.scalars(
        select(OtpChallenge)
        .where(
            OtpChallenge.purpose == _CHALLENGE[gate.purpose],
            OtpChallenge.mobile == gate.mobile,
            OtpChallenge.device_uid == gate.device_uid,
        )
        .order_by(OtpChallenge.created_at.desc())
        .limit(1)
        .with_for_update()
    ).first()


def _token(claims: AccessClaims, challenge: OtpChallenge) -> str:
    return new_visitor_otp_token(
        VisitorOtpClaims(
            tenant_id=claims.tenant_id,
            user_id=claims.user_id,
            challenge_id=challenge.id,
            overridden=challenge.overridden_at is not None,
        )
    )


def send(
    engine: Engine, claims: AccessClaims, mobile: str, purpose: Purpose
) -> OtpMessage | Refusal:
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        gate = _gate(session, claims, mobile, now, purpose)
        if isinstance(gate, Refusal):
            return gate
        message = issue_otp(
            session,
            gate.user,
            gate.device_uid,
            now,
            visitor_mobile=gate.mobile,
            visitor_purpose=_CHALLENGE[purpose],
        )
        if message is None:
            return RATE_LIMITED
        # Written before the SMS goes out: it means issued, not delivered.
        entity = ("otp_challenge", message.challenge_id)
        audit(session, gate.user, "otp.sent", entity=entity, method=_METHOD[purpose])
        return message


def verify(
    engine: Engine, claims: AccessClaims, mobile: str, code: str, purpose: Purpose
) -> str | Refusal:
    """Check the code and return a token for this visitor's mobile."""
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        gate = _gate(session, claims, mobile, now, purpose)
        if isinstance(gate, Refusal):
            return gate
        challenge = _newest(session, gate)
        entity = ("otp_challenge", challenge.id) if challenge else None
        failure = check_challenge(challenge, code, now)
        if failure is not None or challenge is None:
            reason = failure.reason if failure else "expired"
            audit(
                session,
                gate.user,
                "otp.failed",
                entity=entity,
                method=_METHOD[purpose],
                reason_code=reason,
                attempt=failure.attempt if failure else 0,
            )
            return FAILURES[reason]
        audit(session, gate.user, "otp.verified", entity=entity, method=_METHOD[purpose])
        return _token(claims, challenge)


def _override_is_open(session: Session, gate: _Gate, now: datetime) -> bool:
    """Whether this attempt has had two sends, or 60 seconds since its first one.

    An attempt is the sends of the last hour since the visitor's last finished OTP, so an
    earlier visit never opens the override. A send counts even if the SMS provider failed.
    """
    settings = get_settings()
    mine = (
        OtpChallenge.purpose == _CHALLENGE[gate.purpose],
        OtpChallenge.mobile == gate.mobile,
        OtpChallenge.device_uid == gate.device_uid,
    )
    finished = session.scalar(
        select(func.max(OtpChallenge.created_at)).where(
            *mine, or_(OtpChallenge.verified_at.is_not(None), OtpChallenge.used_at.is_not(None))
        )
    )
    since = now - timedelta(hours=1)
    if finished is not None:
        since = max(since, finished)
    sends, first = session.execute(
        select(func.count(), func.min(OtpChallenge.created_at)).where(
            *mine, OtpChallenge.created_at > since
        )
    ).one()
    if first is None:
        return False
    waited = now - first >= timedelta(seconds=settings.override_after_seconds)
    return bool(sends >= settings.override_after_sends or waited)


def override(
    engine: Engine,
    claims: AccessClaims,
    mobile: str,
    purpose: Purpose,
    *,
    reason: OverrideReason,
    note: str,
) -> str | Refusal:
    """Let a visitor in or out without the OTP the client requires. Returns a flagged token."""
    now = utcnow()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        gate = _gate(session, claims, mobile, now, purpose)
        if isinstance(gate, Refusal):
            return gate
        settings = load_settings(session, claims.tenant_id)
        if not (settings.otp_at_check_in if purpose == "check_in" else settings.otp_at_check_out):
            return OTP_NOT_REQUIRED
        challenge = _newest(session, gate)
        if challenge is None or not _override_is_open(session, gate, now):
            return OVERRIDE_TOO_EARLY
        challenge.overridden_at = now
        challenge.override_reason = reason
        challenge.override_note = note
        entity = ("otp_challenge", challenge.id)
        audit(session, gate.user, "otp.override", entity=entity, reason_code=reason)
        return _token(claims, challenge)


def challenge_for_token(
    session: Session, claims: AccessClaims, token: str, mobile: str, purpose: Purpose
) -> OtpChallenge | None:
    """The unused challenge behind a token, locked, if guard, mobile and purpose all match."""
    otp = decode_token(VisitorOtpClaims, token)
    if otp is None or (otp.tenant_id, otp.user_id) != (claims.tenant_id, claims.user_id):
        return None
    challenge = session.scalars(
        select(OtpChallenge)
        .where(
            OtpChallenge.id == otp.challenge_id,
            OtpChallenge.purpose == _CHALLENGE[purpose],
            OtpChallenge.mobile == mobile,
            OtpChallenge.used_at.is_(None),
        )
        .with_for_update()
    ).one_or_none()
    if challenge is None:
        return None
    finished = challenge.overridden_at if otp.overridden else challenge.verified_at
    return challenge if finished is not None else None
