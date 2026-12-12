"""Local OTP challenge lifecycle. The provider adapter is added in WEBREG-03."""

import hashlib
import hmac
import ipaddress
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import AuthOtpChallenge, AuthOtpRateBucket
from app.services.guests import normalize_phone

PURPOSES = frozenset({"access", "password_reset", "set_password"})
ACTIVE_DELIVERY = frozenset({"sent", "uncertain"})
CODE_LIFETIME = timedelta(minutes=3)
RESEND_INTERVAL = timedelta(seconds=60)
MAX_ATTEMPTS = 5
BUCKET_LIMITS = {"phone_hour": 5, "phone_day": 10, "origin_hour": 20}


@dataclass(frozen=True)
class ChallengeIssue:
    status: str
    challenge_id: UUID | None = None
    code: str | None = None
    retry_after: int = 0


def _mac(secret: bytes, label: str, *parts: str) -> str:
    return hmac.new(secret, "\x1f".join((label, *parts)).encode(), hashlib.sha256).hexdigest()


def _require_secret(secret: bytes) -> None:
    if len(secret) < 32:
        raise ValueError("otp_secret_too_short")


def _bucket_window(now: datetime, scope: str) -> datetime:
    if scope == "phone_day":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    return now.replace(minute=0, second=0, microsecond=0)


def issue_challenge(
    session: Session,
    *,
    phone: str,
    purpose: str,
    browser_nonce: str,
    origin_ip: str,
    secret: bytes,
    now: datetime | None = None,
) -> ChallengeIssue:
    """Reserve a pending code; call mark_delivery after the provider result."""
    _require_secret(secret)
    if purpose not in PURPOSES or not re.fullmatch(r"[a-f0-9]{64}", browser_nonce):
        raise ValueError("invalid_otp_request")
    normalized = normalize_phone(phone)
    origin = str(ipaddress.ip_address(origin_ip))
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        raise ValueError("naive_datetime")
    moment = moment.astimezone(UTC)
    phone_key = _mac(secret, "phone", normalized)
    browser_key = _mac(secret, "browser", browser_nonce)
    origin_key = _mac(secret, "origin", origin)
    keys = [("phone_hour", phone_key), ("phone_day", phone_key), ("origin_hour", origin_key)]

    with session.begin():
        # Serialize first-creation and increments even when bucket rows do not exist yet.
        for key in sorted({subject for _, subject in keys}):
            session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key}
            )
        latest = session.scalar(
            select(AuthOtpChallenge)
            .where(AuthOtpChallenge.phone_key == phone_key)
            .order_by(AuthOtpChallenge.created_at.desc(), AuthOtpChallenge.id.desc())
            .limit(1)
        )
        if latest and latest.created_at + RESEND_INTERVAL > moment:
            return ChallengeIssue(
                "rate_limited",
                retry_after=max(
                    1, int((latest.created_at + RESEND_INTERVAL - moment).total_seconds()) + 1
                ),
            )
        buckets = []
        for scope, subject in keys:
            window = _bucket_window(moment, scope)
            bucket = session.scalar(
                select(AuthOtpRateBucket).where(
                    AuthOtpRateBucket.scope == scope,
                    AuthOtpRateBucket.subject_key == subject,
                    AuthOtpRateBucket.window_started_at == window,
                )
            )
            if bucket and bucket.count >= BUCKET_LIMITS[scope]:
                return ChallengeIssue("rate_limited")
            buckets.append((scope, subject, window, bucket))
        for scope, subject, window, bucket in buckets:
            if bucket:
                bucket.count += 1
            else:
                session.add(
                    AuthOtpRateBucket(
                        scope=scope,
                        subject_key=subject,
                        window_started_at=window,
                        count=1,
                    )
                )
        # New request invalidates earlier codes for this phone, across purposes.
        for previous in session.scalars(
            select(AuthOtpChallenge).where(
                AuthOtpChallenge.phone_key == phone_key,
                AuthOtpChallenge.consumed_at.is_(None),
                AuthOtpChallenge.revoked_at.is_(None),
            )
        ):
            previous.revoked_at = moment
        challenge_id = uuid4()
        code = f"{secrets.randbelow(1_000_000):06d}"
        session.add(
            AuthOtpChallenge(
                id=challenge_id,
                phone_key=phone_key,
                browser_key=browser_key,
                purpose=purpose,
                code_mac=_mac(secret, "code", str(challenge_id), purpose, normalized, code),
                created_at=moment,
                expires_at=moment + CODE_LIFETIME,
            )
        )
        return ChallengeIssue("pending", challenge_id=challenge_id, code=code)


def mark_delivery(
    session: Session,
    *,
    challenge_id: UUID,
    status: str,
    now: datetime | None = None,
) -> bool:
    if status not in {"sent", "uncertain", "failed"}:
        raise ValueError("invalid_delivery_status")
    moment = now or datetime.now(UTC)
    with session.begin():
        challenge = session.scalar(
            select(AuthOtpChallenge).where(AuthOtpChallenge.id == challenge_id).with_for_update()
        )
        if (
            not challenge
            or challenge.status != "pending"
            or challenge.revoked_at
            or challenge.consumed_at
            or challenge.expires_at <= moment
        ):
            return False
        challenge.status = status
        if status == "failed":
            challenge.revoked_at = moment
        return True


def verify_challenge(
    session: Session,
    *,
    challenge_id: UUID,
    phone: str,
    purpose: str,
    browser_nonce: str,
    code: str,
    secret: bytes,
    now: datetime | None = None,
) -> bool:
    _require_secret(secret)
    if purpose not in PURPOSES or not re.fullmatch(r"[a-f0-9]{64}", browser_nonce):
        return False
    try:
        normalized = normalize_phone(phone)
    except ValueError:
        return False
    # Accept digits used by Persian/Arabic keyboards without allowing arbitrary Unicode digits.
    translation = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    normalized_code = code.translate(translation)
    moment = now or datetime.now(UTC)
    with session.begin():
        challenge = session.scalar(
            select(AuthOtpChallenge).where(AuthOtpChallenge.id == challenge_id).with_for_update()
        )
        if (
            not challenge
            or challenge.purpose != purpose
            or challenge.phone_key != _mac(secret, "phone", normalized)
            or challenge.browser_key != _mac(secret, "browser", browser_nonce)
            or challenge.status not in ACTIVE_DELIVERY
            or challenge.consumed_at
            or challenge.revoked_at
            or challenge.expires_at <= moment
            or challenge.attempts >= MAX_ATTEMPTS
        ):
            return False
        expected = _mac(secret, "code", str(challenge_id), purpose, normalized, normalized_code)
        if not re.fullmatch(r"[0-9]{6}", normalized_code) or not hmac.compare_digest(
            challenge.code_mac, expected
        ):
            challenge.attempts += 1
            return False
        challenge.consumed_at = moment
        return True
