from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import AuthOtpChallenge, AuthOtpRateBucket
from app.services.otp_challenges import _mac, issue_challenge, mark_delivery, verify_challenge

SECRET = b"local-test-otp-key-with-at-least-thirty-two-bytes"
BROWSER = "a" * 64
PHONE = "09120000000"
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def issue(session, *, now=NOW, phone=PHONE, browser=BROWSER, origin="127.0.0.1"):
    return issue_challenge(
        session,
        phone=phone,
        purpose="access",
        browser_nonce=browser,
        origin_ip=origin,
        secret=SECRET,
        now=now,
    )


def test_code_is_not_stored_and_is_single_use(db_session):
    issued = issue(db_session)
    assert issued.status == "pending"
    challenge = db_session.get(AuthOtpChallenge, issued.challenge_id)
    assert PHONE not in repr(challenge.__dict__)
    assert issued.code not in repr(challenge.__dict__)
    db_session.rollback()
    assert mark_delivery(db_session, challenge_id=issued.challenge_id, status="sent", now=NOW)
    assert verify_challenge(
        db_session,
        challenge_id=issued.challenge_id,
        phone=PHONE,
        purpose="access",
        browser_nonce=BROWSER,
        code=issued.code,
        secret=SECRET,
        now=NOW,
    )
    assert not verify_challenge(
        db_session,
        challenge_id=issued.challenge_id,
        phone=PHONE,
        purpose="access",
        browser_nonce=BROWSER,
        code=issued.code,
        secret=SECRET,
        now=NOW,
    )


def test_wrong_code_persists_attempts_and_browser_purpose_are_bound(db_session):
    issued = issue(db_session)
    assert mark_delivery(db_session, challenge_id=issued.challenge_id, status="sent", now=NOW)
    for _ in range(5):
        assert not verify_challenge(
            db_session,
            challenge_id=issued.challenge_id,
            phone=PHONE,
            purpose="access",
            browser_nonce=BROWSER,
            code="000000" if issued.code != "000000" else "111111",
            secret=SECRET,
            now=NOW,
        )
    challenge = db_session.get(AuthOtpChallenge, issued.challenge_id)
    assert challenge.attempts == 5
    db_session.rollback()
    assert not verify_challenge(
        db_session,
        challenge_id=issued.challenge_id,
        phone=PHONE,
        purpose="access",
        browser_nonce=BROWSER,
        code=issued.code,
        secret=SECRET,
        now=NOW,
    )


def test_resend_cooldown_revokes_previous_code(db_session):
    first = issue(db_session)
    assert issue(db_session, now=NOW + timedelta(seconds=30)).status == "rate_limited"
    second = issue(db_session, now=NOW + timedelta(seconds=61))
    assert second.status == "pending" and second.challenge_id != first.challenge_id
    old = db_session.scalar(
        select(AuthOtpChallenge).where(AuthOtpChallenge.id == first.challenge_id)
    )
    assert old.revoked_at is not None
    db_session.rollback()
    assert not mark_delivery(
        db_session, challenge_id=first.challenge_id, status="sent", now=NOW + timedelta(seconds=61)
    )


def test_daily_rate_limit_persists_and_failed_send_cannot_verify(db_session):
    first = issue(db_session)
    assert mark_delivery(db_session, challenge_id=first.challenge_id, status="failed", now=NOW)
    assert not verify_challenge(
        db_session,
        challenge_id=first.challenge_id,
        phone=PHONE,
        purpose="access",
        browser_nonce=BROWSER,
        code=first.code,
        secret=SECRET,
        now=NOW,
    )
    for hour in range(1, 10):
        assert issue(db_session, now=NOW + timedelta(hours=hour)).status == "pending"
    assert sorted(
        db_session.scalars(
            select(AuthOtpRateBucket.count).where(
                AuthOtpRateBucket.scope == "phone_day",
            )
        ).all()
    ) == [10]
    db_session.commit()
    assert issue(db_session, now=NOW + timedelta(hours=10)).status == "rate_limited"


def test_code_is_bound_to_browser_purpose_and_expiry(db_session):
    issued = issue(db_session)
    assert mark_delivery(db_session, challenge_id=issued.challenge_id, status="uncertain", now=NOW)
    base = dict(
        session=db_session,
        challenge_id=issued.challenge_id,
        phone=PHONE,
        secret=SECRET,
    )
    assert not verify_challenge(
        **base,
        purpose="password_reset",
        browser_nonce=BROWSER,
        code=issued.code,
        now=NOW,
    )
    assert not verify_challenge(
        **base,
        purpose="access",
        browser_nonce="b" * 64,
        code=issued.code,
        now=NOW,
    )
    assert not verify_challenge(
        **base,
        purpose="access",
        browser_nonce=BROWSER,
        code=issued.code,
        now=NOW + timedelta(minutes=3),
    )
    assert verify_challenge(
        **base,
        purpose="access",
        browser_nonce=BROWSER,
        code=issued.code.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")),
        now=NOW + timedelta(minutes=2),
    )


def test_origin_limit_applies_across_different_phone_numbers(db_session):
    for index in range(20):
        phone = f"0912{index:07d}"
        assert issue(db_session, phone=phone, now=NOW).status == "pending"
    assert issue(db_session, phone="09129999999", now=NOW).status == "rate_limited"


def test_concurrent_verification_has_only_one_winner(postgres_engine):
    phone = "09" + f"{uuid4().int % 10**9:09d}"
    origin = "127.0.0.2"
    barrier = Barrier(2)
    with Session(postgres_engine) as session:
        issued = issue(session, phone=phone, origin=origin)
        assert mark_delivery(session, challenge_id=issued.challenge_id, status="sent", now=NOW)

    def try_code():
        with Session(postgres_engine) as session:
            barrier.wait(timeout=5)
            return verify_challenge(
                session,
                challenge_id=issued.challenge_id,
                phone=phone,
                purpose="access",
                browser_nonce=BROWSER,
                code=issued.code,
                secret=SECRET,
                now=NOW,
            )

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: try_code(), range(2)))
        assert sorted(results) == [False, True]
    finally:
        with Session(postgres_engine) as session, session.begin():
            session.execute(
                delete(AuthOtpChallenge).where(AuthOtpChallenge.id == issued.challenge_id)
            )
            session.execute(
                delete(AuthOtpRateBucket).where(
                    AuthOtpRateBucket.subject_key.in_(
                        [
                            _mac(SECRET, "phone", phone),
                            _mac(SECRET, "origin", origin),
                        ]
                    )
                )
            )
