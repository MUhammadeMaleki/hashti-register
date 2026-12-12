from uuid import UUID

import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import Settings
from app.models import Guest, GuestAccount, Wallet
from app.services.auth import AuthError, register_guest
from app.services.otp_accounts import (
    change_password_with_otp,
    complete_otp_account,
    verify_otp,
)
from app.services.otp_challenges import issue_challenge, mark_delivery

PHONE = "09120000991"
NONCE = "c" * 64
SECRET = "b" * 64


def configured() -> Settings:
    return Settings(
        _env_file=None,
        database_url=Settings().database_url,
        auth_secret=SecretStr("a" * 64),
        otp_enabled=True,
        otp_secret=SecretStr(SECRET),
        kavenegar_api_key=SecretStr("fake-key"),
        kavenegar_otp_template="hashti",
        argon2_memory_cost=8192,
        argon2_time_cost=1,
        argon2_parallelism=1,
    )


def challenge(db_session, purpose: str) -> tuple[UUID, str]:
    issued = issue_challenge(
        db_session,
        phone=PHONE,
        purpose=purpose,
        browser_nonce=NONCE,
        origin_ip="127.0.0.1",
        secret=bytes.fromhex(SECRET),
    )
    assert issued.challenge_id and issued.code
    assert mark_delivery(db_session, challenge_id=issued.challenge_id, status="sent")
    return issued.challenge_id, issued.code


def test_new_profile_account_is_passwordless_and_otp_login_preserves_it(db_session):
    settings = configured()
    challenge_id, code = challenge(db_session, "access")
    verified = verify_otp(
        db_session,
        challenge_id=challenge_id,
        phone=PHONE,
        purpose="access",
        code=code,
        browser_nonce=NONCE,
        settings=settings,
    )
    assert verified.status == "complete_profile" and verified.grant
    tokens, guest_id = complete_otp_account(
        db_session,
        grant_token=verified.grant,
        browser_nonce=NONCE,
        first_name="محمد",
        last_name="تستی",
        password=None,
        settings=settings,
    )
    assert tokens.access and guest_id
    account = db_session.scalar(select(GuestAccount).where(GuestAccount.guest_id == guest_id))
    assert account.password_hash is None and account.phone_verified_at is not None
    assert db_session.scalar(select(Wallet).where(Wallet.guest_id == guest_id))
    db_session.rollback()
    with pytest.raises(AuthError) as rejected:
        complete_otp_account(
            db_session,
            grant_token=verified.grant,
            browser_nonce=NONCE,
            first_name="دیگر",
            last_name="نفر",
            password=None,
            settings=settings,
        )
    assert rejected.value.code == "invalid_otp_grant"


def test_existing_profile_is_reused_and_wrong_purpose_cannot_complete(db_session):
    settings = configured()
    with db_session.begin():
        guest = Guest(first_name="قدیمی", last_name="هشتی", phone=PHONE)
        db_session.add(guest)
        db_session.flush()
        db_session.add(Wallet(guest_id=guest.id, balance=12345))
        guest_id = guest.id
    challenge_id, code = challenge(db_session, "access")
    verified = verify_otp(
        db_session,
        challenge_id=challenge_id,
        phone=PHONE,
        purpose="access",
        code=code,
        browser_nonce=NONCE,
        settings=settings,
    )
    assert verified.status == "complete_account"
    _, completed_id = complete_otp_account(
        db_session,
        grant_token=verified.grant,
        browser_nonce=NONCE,
        first_name="نام جدید",
        last_name="نادیده",
        password=None,
        settings=settings,
    )
    assert completed_id == guest_id
    assert db_session.scalar(select(Guest).where(Guest.id == guest_id)).first_name == "قدیمی"
    assert db_session.scalar(select(Wallet).where(Wallet.guest_id == guest_id)).balance == 12345


def test_reset_password_requires_reset_grant_and_revokes_old_sessions(db_session):
    settings = configured()
    guest_id, account_id = register_guest(
        db_session,
        first_name="تست",
        last_name="بازیابی",
        phone=PHONE,
        password="old-password-123",
        settings=settings,
    )
    assert guest_id and account_id
    challenge_id, code = challenge(db_session, "password_reset")
    verified = verify_otp(
        db_session,
        challenge_id=challenge_id,
        phone=PHONE,
        purpose="password_reset",
        code=code,
        browser_nonce=NONCE,
        settings=settings,
    )
    assert verified.status == "set_password"
    with pytest.raises(AuthError) as rejected:
        change_password_with_otp(
            db_session,
            grant_token=verified.grant,
            browser_nonce=NONCE,
            purpose="set_password",
            new_password="new-password-123",
            settings=settings,
            actor_account_id=account_id,
        )
    assert rejected.value.code == "invalid_otp_grant"
    tokens = change_password_with_otp(
        db_session,
        grant_token=verified.grant,
        browser_nonce=NONCE,
        purpose="password_reset",
        new_password="new-password-123",
        settings=settings,
    )
    assert tokens.refresh


def test_inactive_account_cannot_use_access_otp(db_session):
    settings = configured()
    _, account_id = register_guest(
        db_session,
        first_name="تست",
        last_name="غیرفعال",
        phone=PHONE,
        password="old-password-123",
        settings=settings,
    )
    with db_session.begin():
        db_session.get(GuestAccount, account_id).is_active = False
    challenge_id, code = challenge(db_session, "access")
    with pytest.raises(AuthError) as rejected:
        verify_otp(
            db_session,
            challenge_id=challenge_id,
            phone=PHONE,
            purpose="access",
            code=code,
            browser_nonce=NONCE,
            settings=settings,
        )
    assert rejected.value.code == "account_unavailable"
