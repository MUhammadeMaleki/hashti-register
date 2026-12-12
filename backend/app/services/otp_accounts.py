"""OTP-backed guest account and password operations."""

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import AuthTokens, hash_password
from app.models import Guest, GuestAccount, Wallet
from app.repositories import auth as auth_repo
from app.services.auth import AuthError, audit, create_guest_session, revoke_actor_sessions
from app.services.guests import normalize_phone
from app.services.otp_challenges import verify_challenge
from app.services.otp_grants import consume_grant, issue_grant


@dataclass(frozen=True)
class OtpVerification:
    status: str
    tokens: AuthTokens | None = None
    grant: str | None = None
    must_change_password: bool = False


def verify_otp(
    session: Session,
    *,
    challenge_id: UUID,
    phone: str,
    purpose: str,
    code: str,
    browser_nonce: str,
    settings: Settings,
    actor_account_id: int | None = None,
) -> OtpVerification:
    secret = bytes.fromhex(settings.otp_secret.get_secret_value())
    normalized = normalize_phone(phone)
    if not verify_challenge(
        session,
        challenge_id=challenge_id,
        phone=normalized,
        purpose=purpose,
        browser_nonce=browser_nonce,
        code=code,
        secret=secret,
    ):
        raise AuthError("invalid_otp")
    with session.begin():
        account = auth_repo.guest_account_by_phone(session, normalized, lock=True)
        if account is not None and not account.is_active:
            raise AuthError("account_unavailable", 403)
        if purpose == "access":
            if account is not None:
                if account.locked_until and account.locked_until > datetime.now(UTC):
                    raise AuthError("account_unavailable", 403)
                if account.must_change_password:
                    account.temp_password_expires_at = None
                account.phone_verified_at = datetime.now(UTC)
                tokens = create_guest_session(session, account=account, settings=settings)
                audit(session, "auth.otp_login", "guest_account", account.id)
                return OtpVerification(
                    "authenticated",
                    tokens=tokens,
                    must_change_password=account.must_change_password,
                )
            guest = auth_repo.guest_by_phone(session, normalized)
            outcome = "complete_account" if guest else "complete_profile"
        elif purpose == "password_reset":
            if account is None:
                raise AuthError("invalid_otp")
            outcome = "set_password"
        elif purpose == "set_password":
            if account is None or account.id != actor_account_id or account.password_hash:
                raise AuthError("invalid_otp")
            outcome = "set_password"
        else:
            raise AuthError("invalid_otp")
        account_id = account.id if account else None
    grant = issue_grant(
        session,
        phone=normalized,
        purpose=purpose,
        browser_nonce=browser_nonce,
        account_id=account_id,
        secret=secret,
    )
    return OtpVerification(outcome, grant=grant)


def complete_otp_account(
    session: Session,
    *,
    grant_token: str,
    browser_nonce: str,
    first_name: str | None,
    last_name: str | None,
    password: str | None,
    settings: Settings,
) -> tuple[AuthTokens, int]:
    secret = bytes.fromhex(settings.otp_secret.get_secret_value())
    if password is not None and len(password) < 12:
        raise AuthError("weak_password", 422)
    with session.begin():
        grant = consume_grant(
            session,
            token=grant_token,
            purpose="access",
            browser_nonce=browser_nonce,
            secret=secret,
        )
        if grant is None or grant.account_id is not None:
            raise AuthError("invalid_otp_grant")
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": grant.phone},
        )
        account = auth_repo.guest_account_by_phone(session, grant.phone, lock=True)
        if account is not None:
            if not account.is_active:
                raise AuthError("account_unavailable", 403)
            account.phone_verified_at = datetime.now(UTC)
            return create_guest_session(
                session, account=account, settings=settings
            ), account.guest_id
        guest = auth_repo.guest_by_phone(session, grant.phone, lock=True)
        if guest is None:
            first, last = (first_name or "").strip(), (last_name or "").strip()
            if not first or not last or len(first) > 100 or len(last) > 100:
                raise AuthError("profile_required", 422)
            guest = Guest(first_name=first, last_name=last, phone=grant.phone)
            session.add(guest)
            session.flush()
            session.add(Wallet(guest_id=guest.id, balance=0))
        elif auth_repo.wallet_id_by_guest_id(session, guest.id) is None:
            raise AuthError("profile_incomplete", 409)
        account = GuestAccount(
            guest_id=guest.id,
            phone=grant.phone,
            password_hash=hash_password(password, settings) if password else None,
            phone_verified_at=datetime.now(UTC),
        )
        session.add(account)
        session.flush()
        tokens = create_guest_session(session, account=account, settings=settings)
        audit(session, "auth.otp_account_created", "guest_account", account.id)
        return tokens, guest.id


def change_password_with_otp(
    session: Session,
    *,
    grant_token: str,
    browser_nonce: str,
    purpose: str,
    new_password: str,
    settings: Settings,
    actor_account_id: int | None = None,
) -> AuthTokens:
    if purpose not in {"password_reset", "set_password"}:
        raise AuthError("invalid_otp_grant")
    if len(new_password) < 12:
        raise AuthError("weak_password", 422)
    secret = bytes.fromhex(settings.otp_secret.get_secret_value())
    with session.begin():
        grant = consume_grant(
            session,
            token=grant_token,
            purpose=purpose,
            browser_nonce=browser_nonce,
            secret=secret,
        )
        if grant is None or grant.account_id is None:
            raise AuthError("invalid_otp_grant")
        account = auth_repo.guest_account_by_id(session, grant.account_id, lock=True)
        if account is None or not account.is_active or account.phone != grant.phone:
            raise AuthError("account_unavailable", 403)
        if purpose == "set_password" and (
            actor_account_id != account.id or account.password_hash is not None
        ):
            raise AuthError("invalid_otp_grant")
        account.password_hash = hash_password(new_password, settings)
        account.must_change_password = False
        account.temp_password_expires_at = None
        account.failed_login_count = 0
        account.locked_until = None
        account.phone_verified_at = datetime.now(UTC)
        revoke_actor_sessions(session, actor_type="guest", actor_id=account.id)
        tokens = create_guest_session(session, account=account, settings=settings)
        audit(session, "auth.otp_password_changed", "guest_account", account.id)
        return tokens
