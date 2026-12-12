"""One-use browser-bound grants issued only after OTP verification."""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuthOtpGrant
from app.services.guests import normalize_phone

GRANT_LIFETIME = timedelta(minutes=10)


def _browser_key(secret: bytes, nonce: str) -> str:
    return hmac.new(secret, f"browser\x1f{nonce}".encode(), hashlib.sha256).hexdigest()


def issue_grant(
    session: Session,
    *,
    phone: str,
    purpose: str,
    browser_nonce: str,
    account_id: int | None,
    secret: bytes,
) -> str:
    if purpose not in {"access", "password_reset", "set_password"}:
        raise ValueError("invalid_grant_purpose")
    token = secrets.token_urlsafe(48)
    with session.begin():
        session.add(
            AuthOtpGrant(
                token_hash=hashlib.sha256(token.encode()).hexdigest(),
                phone=normalize_phone(phone),
                browser_key=_browser_key(secret, browser_nonce),
                purpose=purpose,
                account_id=account_id,
                expires_at=datetime.now(UTC) + GRANT_LIFETIME,
            )
        )
    return token


def consume_grant(
    session: Session,
    *,
    token: str,
    purpose: str,
    browser_nonce: str,
    secret: bytes,
) -> AuthOtpGrant | None:
    """Caller holds a transaction; row lock serializes competing completions."""
    if len(token) > 256 or not token:
        return None
    grant = session.scalar(
        select(AuthOtpGrant)
        .where(AuthOtpGrant.token_hash == hashlib.sha256(token.encode()).hexdigest())
        .with_for_update()
    )
    if (
        grant is None
        or grant.purpose != purpose
        or not hmac.compare_digest(grant.browser_key, _browser_key(secret, browser_nonce))
        or grant.expires_at <= datetime.now(UTC)
        or grant.consumed_at is not None
    ):
        return None
    grant.consumed_at = datetime.now(UTC)
    return grant
