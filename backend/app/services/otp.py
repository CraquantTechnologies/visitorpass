"""One-time passwords: issue, count and check. Stored only as an HMAC."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import OtpChallenge, User
from app.security import digests_match, new_otp, otp_digest
from app.settings import get_settings

GUARD_LOGIN = "guard_login"
VISITOR_CHECK_IN = "visitor_check_in"
VISITOR_CHECK_OUT = "visitor_check_out"

# Namespaces for pg_advisory_xact_lock; always taken in this order.
_MOBILE_LOCK = 0x4F54504D  # "OTPM"
_DEVICE_LOCK = 0x4F545044  # "OTPD"


@dataclass(frozen=True)
class OtpMessage:
    """A code to send once the transaction has committed. The code never shows in a repr."""

    challenge_id: uuid.UUID
    mobile: str = field(repr=False)
    code: str = field(repr=False)


def issue_otp(
    session: Session,
    user: User,
    device_uid: uuid.UUID,
    now: datetime,
    *,
    visitor_mobile: str | None = None,
    visitor_purpose: str = VISITOR_CHECK_IN,
) -> OtpMessage | None:
    """Store a new challenge, or return None if a send limit is reached.

    It goes to the guard signing in or, with visitor_mobile, to a visitor. Each
    purpose has its own limits, so a busy entry cannot block an exit or a guard's sign-in.

    The limits count rows, one per send. The advisory locks stop parallel requests, which may
    be for different guards on one phone, from all passing the count together.
    """
    settings = get_settings()
    if visitor_mobile is None:
        assert user.mobile is not None  # noqa: S101 - users_guard_fields_check
        purpose, mobile = GUARD_LOGIN, user.mobile
        mobile_limit = settings.otp_sends_per_mobile_per_hour
        device_limit = settings.otp_sends_per_device_per_hour
    else:
        purpose, mobile = visitor_purpose, visitor_mobile
        mobile_limit = settings.visitor_otp_sends_per_mobile_per_hour
        device_limit = settings.visitor_otp_sends_per_device_per_hour
    for namespace, value in ((_MOBILE_LOCK, mobile), (_DEVICE_LOCK, str(device_uid))):
        key = func.hashtext(f"{user.tenant_id}:{value}")
        session.execute(select(func.pg_advisory_xact_lock(namespace, key)))

    recent = select(func.count()).where(
        OtpChallenge.purpose == purpose, OtpChallenge.created_at > now - timedelta(hours=1)
    )
    by_mobile = session.scalar(recent.where(OtpChallenge.mobile == mobile)) or 0
    by_device = session.scalar(recent.where(OtpChallenge.device_uid == device_uid)) or 0
    if by_mobile >= mobile_limit or by_device >= device_limit:
        return None

    message = OtpMessage(challenge_id=uuid.uuid4(), mobile=mobile, code=new_otp())
    session.add(
        OtpChallenge(
            id=message.challenge_id,
            tenant_id=user.tenant_id,
            created_at=now,
            purpose=purpose,
            user_id=user.id,
            mobile=mobile,
            device_uid=device_uid,
            code_hmac=otp_digest(message.challenge_id, message.code),
            expires_at=now + timedelta(minutes=settings.otp_ttl_minutes),
        )
    )
    session.flush()
    return message


@dataclass(frozen=True)
class OtpFailure:
    reason: str
    challenge_id: uuid.UUID | None
    attempt: int


def check_otp(
    session: Session, user: User, device_uid: uuid.UUID, code: str, now: datetime
) -> OtpFailure | None:
    """Check a guard's newest challenge and use it up. The caller holds the user row's lock.

    An OTP that went to a mobile the guard no longer has counts as expired.
    """
    challenge = session.scalars(
        select(OtpChallenge)
        .where(
            OtpChallenge.purpose == GUARD_LOGIN,
            OtpChallenge.user_id == user.id,
            OtpChallenge.device_uid == device_uid,
        )
        .order_by(OtpChallenge.created_at.desc())
        .limit(1)
    ).first()
    if challenge is not None and challenge.mobile != user.mobile:
        return OtpFailure("expired", challenge.id, challenge.attempts)
    return check_challenge(challenge, code, now)


def check_challenge(challenge: OtpChallenge | None, code: str, now: datetime) -> OtpFailure | None:
    """Check a code and mark the challenge verified. The caller holds a lock that covers it."""
    if challenge is None:
        return OtpFailure("expired", None, 0)
    done = challenge.verified_at is not None or challenge.overridden_at is not None
    if done or challenge.expires_at <= now:
        return OtpFailure("expired", challenge.id, challenge.attempts)
    if challenge.attempts >= get_settings().otp_max_attempts:
        return OtpFailure("too_many_attempts", challenge.id, challenge.attempts)
    if not digests_match(challenge.code_hmac, otp_digest(challenge.id, code)):
        challenge.attempts += 1
        return OtpFailure("wrong_code", challenge.id, challenge.attempts)
    challenge.verified_at = now
    return None
