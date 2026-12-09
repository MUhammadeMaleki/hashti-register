from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier

import pytest
from sqlalchemy import func, select
from test_management import management_environment  # noqa: F401

from app.core.database import build_session_factory
from app.models import (
    AuditLog,
    BotLink,
    BotOutbox,
    Event,
    EventSecretary,
    Guest,
    GuestAccount,
    IdempotencyRequest,
    PaymentSubmission,
    Registration,
    User,
    Wallet,
    WalletTransaction,
)
from app.services.auth import Actor
from app.services.finance import FinanceError
from app.services.payment_review import review_payment


def make_staff_link(user_id: int, platform_user_id: int, platform: str = "telegram") -> BotLink:
    return BotLink(
        platform=platform,
        platform_user_id=platform_user_id,
        platform_chat_id=platform_user_id + 1000,
        actor_type="user",
        user_id=user_id,
        linked_via="web_token",
    )


def make_guest_link(
    guest_id: int,
    platform_user_id: int,
    platform: str = "telegram",
    *,
    revoked: bool = False,
) -> BotLink:
    return BotLink(
        platform=platform,
        platform_user_id=platform_user_id,
        platform_chat_id=platform_user_id + 2000,
        actor_type="guest",
        guest_id=guest_id,
        linked_via="share_contact",
        revoked_at=datetime.now(UTC) if revoked else None,
        revoked_reason="user_unlinked" if revoked else None,
    )


def make_submitted_outbox(
    *,
    dedup_key: str,
    link: BotLink,
    payment_id: int,
    status: str,
    sent_message_id: int | None = None,
) -> BotOutbox:
    return BotOutbox(
        dedup_key=dedup_key,
        platform=link.platform,
        bot_link_id=link.id,
        chat_id=link.platform_chat_id,
        event_type="payment_submitted",
        ref_entity_type="payment_submission",
        ref_entity_id=payment_id,
        payload_json={"payment_id": payment_id},
        status=status,
        sent_message_id=sent_message_id,
        sent_at=datetime.now(UTC) if status == "sent" else None,
    )


def seed_review_actors(session, event_id: int) -> tuple[User, User]:
    boss = User(
        username="review-boss",
        full_name="مدیر کل",
        password_hash="hash",
        role="super_admin",
    )
    secretary = User(
        username="review-secretary",
        full_name="دبیر رویداد",
        password_hash="hash",
        role="secretary",
    )
    session.add_all([boss, secretary])
    session.flush()
    session.add(EventSecretary(event_id=event_id, user_id=secretary.id))
    session.flush()
    return boss, secretary


def test_approve_payment_skips_pending_queues_clear_and_notifies_guest(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        event = Event(event_number=701, title="هشتی بررسی رسید", registration_status="closed")
        guest_profile = Guest(first_name="مهمان", last_name="ربات", phone="09120000701")
        session.add_all([event, guest_profile])
        session.flush()
        wallet = Wallet(guest_id=guest_profile.id, balance=100)
        session.add(wallet)
        session.add(Registration(event_id=event.id, guest_id=guest_profile.id, source="telegram"))
        boss, secretary = seed_review_actors(session, event.id)
        session.add(
            WalletTransaction(
                wallet_id=wallet.id,
                type="manual_adjust",
                amount=100,
                note="موجودی اولیه تست",
                actor_type="user",
                actor_id=boss.id,
                idempotency_key="seed-balance-701",
            )
        )
        staff_tg = make_staff_link(secretary.id, 7401, "telegram")
        staff_bale = make_staff_link(secretary.id, 7402, "bale")
        boss_tg = make_staff_link(boss.id, 7403, "telegram")
        boss_bale = make_staff_link(boss.id, 7404, "bale")
        guest_tg = make_guest_link(guest_profile.id, 7501, "telegram")
        guest_bale = make_guest_link(guest_profile.id, 7502, "bale")
        guest_revoked = make_guest_link(guest_profile.id, 7503, "telegram", revoked=True)
        payment = PaymentSubmission(
            guest_id=guest_profile.id,
            event_id=event.id,
            amount=350,
            tracking_code="PAY-701",
            idempotency_key="pay-701-key",
            source="telegram",
        )
        other_payment = PaymentSubmission(
            guest_id=guest_profile.id,
            event_id=event.id,
            amount=120,
            tracking_code="PAY-OTHER",
            idempotency_key="pay-other-key",
            source="web",
        )
        session.add_all(
            [
                staff_tg,
                staff_bale,
                boss_tg,
                boss_bale,
                guest_tg,
                guest_bale,
                guest_revoked,
                payment,
                other_payment,
            ]
        )
        session.flush()
        pending_row = make_submitted_outbox(
            dedup_key=f"pay_sub:{payment.id}:{staff_tg.id}",
            link=staff_tg,
            payment_id=payment.id,
            status="pending",
        )
        sent_with_msg = make_submitted_outbox(
            dedup_key=f"pay_sub:{payment.id}:{staff_bale.id}",
            link=staff_bale,
            payment_id=payment.id,
            status="sent",
            sent_message_id=9901,
        )
        sent_without_msg = make_submitted_outbox(
            dedup_key=f"pay_sub:{payment.id}:{boss_tg.id}",
            link=boss_tg,
            payment_id=payment.id,
            status="sent",
            sent_message_id=None,
        )
        processing_row = make_submitted_outbox(
            dedup_key=f"pay_sub:{payment.id}:{boss_bale.id}",
            link=boss_bale,
            payment_id=payment.id,
            status="processing",
        )
        other_pending = make_submitted_outbox(
            dedup_key=f"pay_sub:{other_payment.id}:{staff_tg.id}",
            link=staff_tg,
            payment_id=other_payment.id,
            status="pending",
        )
        session.add_all(
            [pending_row, sent_with_msg, sent_without_msg, processing_row, other_pending]
        )
        session.flush()
        payment_id = payment.id
        event_id = event.id
        guest_id = guest_profile.id
        secretary_id = secretary.id
        pending_id = pending_row.id
        sent_with_msg_id = sent_with_msg.id
        sent_without_msg_id = sent_without_msg.id
        processing_id = processing_row.id
        other_pending_id = other_pending.id
        expected_guest_link_ids = {guest_tg.id, guest_bale.id}

    actor = Actor(type="user", id=secretary_id, session_id=1, role="secretary")
    with factory() as session:
        first = review_payment(
            session,
            payment_id=payment_id,
            approve=True,
            reason=None,
            actor=actor,
            key="bot:telegram:approve:701",
        )
        replay = review_payment(
            session,
            payment_id=payment_id,
            approve=True,
            reason=None,
            actor=actor,
            key="bot:telegram:approve:701",
        )
        assert first.body == replay.body
        assert first.body["status"] == "approved"
        assert first.body["wallet_balance"] == 450

    with factory() as session:
        assert session.scalar(select(Wallet.balance).where(Wallet.guest_id == guest_id)) == 450
        assert (
            session.scalar(
                select(func.count())
                .select_from(WalletTransaction)
                .where(WalletTransaction.type == "topup")
            )
            == 1
        )
        assert session.get(BotOutbox, pending_id).status == "skipped"
        assert session.get(BotOutbox, sent_with_msg_id).status == "sent"
        assert session.get(BotOutbox, sent_without_msg_id).status == "sent"
        assert session.get(BotOutbox, processing_id).status == "processing"
        assert session.get(BotOutbox, other_pending_id).status == "pending"

        clear_rows = session.scalars(
            select(BotOutbox).where(BotOutbox.event_type == "payment_buttons_clear")
        ).all()
        assert len(clear_rows) == 1
        assert clear_rows[0].parent_outbox_id == sent_with_msg_id
        assert clear_rows[0].dedup_key == f"pay_clear:{payment_id}:{sent_with_msg_id}"
        assert clear_rows[0].ref_entity_type == "payment_submission"
        assert clear_rows[0].ref_entity_id == payment_id
        assert clear_rows[0].status == "pending"
        assert clear_rows[0].payload_json == {
            "payment_id": payment_id,
            "event_id": event_id,
            "status": "approved",
            "message_id": 9901,
        }

        reviewed_rows = session.scalars(
            select(BotOutbox)
            .where(BotOutbox.event_type == "payment_reviewed")
            .order_by(BotOutbox.id)
        ).all()
        assert {row.bot_link_id for row in reviewed_rows} == expected_guest_link_ids
        assert {row.platform for row in reviewed_rows} == {"telegram", "bale"}
        for row in reviewed_rows:
            assert row.status == "pending"
            assert row.dedup_key == f"pay_reviewed:{payment_id}:{row.bot_link_id}"
            assert row.ref_entity_type == "payment_submission"
            assert row.ref_entity_id == payment_id
            assert row.payload_json == {
                "payment_id": payment_id,
                "status": "approved",
                "amount": 350,
                "tracking_code": "PAY-701",
                "event_id": event_id,
                "event_number": 701,
                "event_title": "هشتی بررسی رسید",
                "reject_reason": None,
                "wallet_balance": 450,
                "settled_amount": 0,
                "remaining_debt": 0,
            }


def test_reject_payment_notifies_active_guest_and_skips_inactive_guest_account(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        event = Event(event_number=702, title="هشتی رد رسید", registration_status="closed")
        active_guest = Guest(first_name="فعال", last_name="مهمان", phone="09120000702")
        disabled_guest = Guest(first_name="مسدود", last_name="مهمان", phone="09120000703")
        session.add_all([event, active_guest, disabled_guest])
        session.flush()
        session.add_all(
            [
                Wallet(guest_id=active_guest.id, balance=0),
                Wallet(guest_id=disabled_guest.id, balance=0),
                GuestAccount(
                    guest_id=disabled_guest.id,
                    phone=disabled_guest.phone,
                    password_hash="hash",
                    is_active=False,
                ),
            ]
        )
        boss, _ = seed_review_actors(session, event.id)
        boss_tg = make_staff_link(boss.id, 7411, "telegram")
        active_link = make_guest_link(active_guest.id, 7511, "bale")
        disabled_link = make_guest_link(disabled_guest.id, 7512, "telegram")
        payment_active = PaymentSubmission(
            guest_id=active_guest.id,
            event_id=event.id,
            amount=200,
            tracking_code="REJ-1",
            idempotency_key="rej-1-key",
            source="bale",
        )
        payment_disabled = PaymentSubmission(
            guest_id=disabled_guest.id,
            event_id=None,
            amount=150,
            tracking_code="REJ-2",
            idempotency_key="rej-2-key",
            source="web",
        )
        session.add_all([boss_tg, active_link, disabled_link, payment_active, payment_disabled])
        session.flush()
        sent_notice = make_submitted_outbox(
            dedup_key=f"pay_sub:{payment_active.id}:{boss_tg.id}",
            link=boss_tg,
            payment_id=payment_active.id,
            status="sent",
            sent_message_id=8801,
        )
        session.add(sent_notice)
        session.flush()
        boss_id = boss.id
        event_id = event.id
        active_payment_id = payment_active.id
        disabled_payment_id = payment_disabled.id
        active_link_id = active_link.id
        sent_notice_id = sent_notice.id

    actor = Actor(type="user", id=boss_id, session_id=1, role="super_admin")
    with factory() as session:
        rejected = review_payment(
            session,
            payment_id=active_payment_id,
            approve=False,
            reason="  تصویر رسید ناخوانا است  ",
            actor=actor,
            key="reject-active",
        )
        assert rejected.body["status"] == "rejected"
        assert rejected.body["reject_reason"] == "تصویر رسید ناخوانا است"
        assert rejected.body["wallet_balance"] is None

        rejected_disabled = review_payment(
            session,
            payment_id=disabled_payment_id,
            approve=False,
            reason=None,
            actor=actor,
            key="reject-disabled",
        )
        assert rejected_disabled.body["status"] == "rejected"

    with factory() as session:
        assert session.scalar(select(func.count()).select_from(WalletTransaction)) == 0
        clear_row = session.scalar(
            select(BotOutbox).where(BotOutbox.event_type == "payment_buttons_clear")
        )
        assert clear_row is not None
        assert clear_row.parent_outbox_id == sent_notice_id
        assert clear_row.payload_json["status"] == "rejected"
        assert clear_row.payload_json["message_id"] == 8801

        reviewed_rows = session.scalars(
            select(BotOutbox).where(BotOutbox.event_type == "payment_reviewed")
        ).all()
        assert len(reviewed_rows) == 1
        assert reviewed_rows[0].bot_link_id == active_link_id
        assert reviewed_rows[0].payload_json == {
            "payment_id": active_payment_id,
            "status": "rejected",
            "amount": 200,
            "tracking_code": "REJ-1",
            "event_id": event_id,
            "event_number": 702,
            "event_title": "هشتی رد رسید",
            "reject_reason": "تصویر رسید ناخوانا است",
            "wallet_balance": None,
            "settled_amount": 0,
            "remaining_debt": None,
        }


def test_stale_button_second_review_rejected_without_duplicate_charge_or_outbox(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        event = Event(event_number=703, title="دکمه جامانده", registration_status="closed")
        guest_profile = Guest(first_name="جامانده", last_name="تست", phone="09120000704")
        session.add_all([event, guest_profile])
        session.flush()
        session.add(Wallet(guest_id=guest_profile.id, balance=0))
        boss, secretary = seed_review_actors(session, event.id)
        sec_link = make_staff_link(secretary.id, 7421, "telegram")
        guest_link = make_guest_link(guest_profile.id, 7521, "telegram")
        payment = PaymentSubmission(
            guest_id=guest_profile.id,
            event_id=event.id,
            amount=500,
            tracking_code="STALE-1",
            idempotency_key="stale-1-key",
            source="telegram",
        )
        session.add_all([sec_link, guest_link, payment])
        session.flush()
        # Crash left the Telegram message with active buttons and no saved sent_message_id.
        stale_notice = make_submitted_outbox(
            dedup_key=f"pay_sub:{payment.id}:{sec_link.id}",
            link=sec_link,
            payment_id=payment.id,
            status="sent",
            sent_message_id=None,
        )
        session.add(stale_notice)
        session.flush()
        boss_id, secretary_id = boss.id, secretary.id
        payment_id, guest_id = payment.id, guest_profile.id

    boss_actor = Actor(type="user", id=boss_id, session_id=1, role="super_admin")
    sec_actor = Actor(type="user", id=secretary_id, session_id=2, role="secretary")
    with factory() as session:
        approved = review_payment(
            session,
            payment_id=payment_id,
            approve=True,
            reason=None,
            actor=boss_actor,
            key="web-approve-first",
        )
        assert approved.body["status"] == "approved"
        assert approved.body["wallet_balance"] == 500

    with factory() as session:
        with pytest.raises(FinanceError) as stale_approve:
            review_payment(
                session,
                payment_id=payment_id,
                approve=True,
                reason=None,
                actor=sec_actor,
                key=f"bot:telegram:approve:{payment_id}:{secretary_id}",
            )
        assert stale_approve.value.code == "payment_already_reviewed"
        assert stale_approve.value.status == 409

    with factory() as session:
        with pytest.raises(FinanceError) as stale_reject:
            review_payment(
                session,
                payment_id=payment_id,
                approve=False,
                reason="تلاش با دکمه قدیمی",
                actor=sec_actor,
                key=f"bot:telegram:reject:{payment_id}:{secretary_id}",
            )
        assert stale_reject.value.code == "payment_already_reviewed"
        assert stale_reject.value.status == 409

    with factory() as session:
        stored = session.get(PaymentSubmission, payment_id)
        assert stored.status == "approved"
        assert stored.reviewed_by == boss_id
        assert session.scalar(select(Wallet.balance).where(Wallet.guest_id == guest_id)) == 500
        assert session.scalar(select(func.count()).select_from(WalletTransaction)) == 1
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action.in_(["payment.approve", "payment.reject"]))
            )
            == 1
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(BotOutbox)
                .where(BotOutbox.event_type == "payment_buttons_clear")
            )
            == 0
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(BotOutbox)
                .where(BotOutbox.event_type == "payment_reviewed")
            )
            == 1
        )


def test_concurrent_web_and_bot_approval_charges_once_and_queues_single_outbox_set(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        event = Event(event_number=704, title="مسابقه بررسی رسید", registration_status="closed")
        guest_profile = Guest(first_name="هم‌زمان", last_name="مهمان", phone="09120000705")
        session.add_all([event, guest_profile])
        session.flush()
        session.add(Wallet(guest_id=guest_profile.id, balance=0))
        boss, secretary = seed_review_actors(session, event.id)
        boss_link = make_staff_link(boss.id, 7431, "telegram")
        sec_link = make_staff_link(secretary.id, 7432, "bale")
        guest_link = make_guest_link(guest_profile.id, 7531, "telegram")
        payment = PaymentSubmission(
            guest_id=guest_profile.id,
            event_id=event.id,
            amount=400,
            tracking_code="RACE-704",
            idempotency_key="race-704-key",
            source="telegram",
        )
        session.add_all([boss_link, sec_link, guest_link, payment])
        session.flush()
        pending_notice = make_submitted_outbox(
            dedup_key=f"pay_sub:{payment.id}:{boss_link.id}",
            link=boss_link,
            payment_id=payment.id,
            status="pending",
        )
        sent_notice = make_submitted_outbox(
            dedup_key=f"pay_sub:{payment.id}:{sec_link.id}",
            link=sec_link,
            payment_id=payment.id,
            status="sent",
            sent_message_id=7701,
        )
        session.add_all([pending_notice, sent_notice])
        session.flush()
        boss_id, secretary_id = boss.id, secretary.id
        payment_id, guest_id = payment.id, guest_profile.id
        pending_id = pending_notice.id

    gate = Barrier(2)
    boss_actor = Actor(type="user", id=boss_id, session_id=1, role="super_admin")
    sec_actor = Actor(type="user", id=secretary_id, session_id=2, role="secretary")

    def run_review(actor: Actor, key: str):
        with factory() as session:
            gate.wait()
            try:
                return review_payment(
                    session,
                    payment_id=payment_id,
                    approve=True,
                    reason=None,
                    actor=actor,
                    key=key,
                ).body
            except FinanceError as error:
                return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        web_future = pool.submit(run_review, boss_actor, "web-race-key")
        bot_future = pool.submit(
            run_review, sec_actor, f"bot:bale:approve:{payment_id}:{secretary_id}"
        )
        outcomes = [web_future.result(timeout=15), bot_future.result(timeout=15)]

    assert sum(isinstance(outcome, dict) for outcome in outcomes) == 1
    assert "payment_already_reviewed" in outcomes
    with factory() as session:
        assert session.scalar(select(Wallet.balance).where(Wallet.guest_id == guest_id)) == 400
        assert session.scalar(select(func.count()).select_from(WalletTransaction)) == 1
        assert session.get(BotOutbox, pending_id).status == "skipped"
        assert (
            session.scalar(
                select(func.count())
                .select_from(BotOutbox)
                .where(BotOutbox.event_type == "payment_buttons_clear")
            )
            == 1
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(BotOutbox)
                .where(BotOutbox.event_type == "payment_reviewed")
            )
            == 1
        )


def test_outbox_failure_rolls_back_payment_review_and_wallet_topup(
    management_environment, monkeypatch  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        event = Event(event_number=705, title="برگشت تراکنش بررسی", registration_status="closed")
        guest_profile = Guest(first_name="برگشت", last_name="رسید", phone="09120000706")
        session.add_all([event, guest_profile])
        session.flush()
        session.add(Wallet(guest_id=guest_profile.id, balance=0))
        boss, _ = seed_review_actors(session, event.id)
        boss_link = make_staff_link(boss.id, 7441, "telegram")
        payment = PaymentSubmission(
            guest_id=guest_profile.id,
            event_id=event.id,
            amount=300,
            tracking_code="RB-705",
            idempotency_key="rb-705-key",
            source="web",
        )
        session.add_all([boss_link, payment])
        session.flush()
        pending_notice = make_submitted_outbox(
            dedup_key=f"pay_sub:{payment.id}:{boss_link.id}",
            link=boss_link,
            payment_id=payment.id,
            status="pending",
        )
        session.add(pending_notice)
        session.flush()
        boss_id = boss.id
        payment_id, guest_id = payment.id, guest_profile.id
        pending_id = pending_notice.id

    def fail_outbox(*args, **kwargs):
        raise RuntimeError("simulated review outbox failure")

    monkeypatch.setattr("app.services.payment_review.queue_payment_reviewed", fail_outbox)
    actor = Actor(type="user", id=boss_id, session_id=1, role="super_admin")
    with factory() as session, pytest.raises(RuntimeError, match="simulated review outbox failure"):
        review_payment(
            session,
            payment_id=payment_id,
            approve=True,
            reason=None,
            actor=actor,
            key="rollback-review-key",
        )

    with factory() as session:
        stored = session.get(PaymentSubmission, payment_id)
        assert stored.status == "pending"
        assert stored.reviewed_by is None
        assert session.scalar(select(Wallet.balance).where(Wallet.guest_id == guest_id)) == 0
        assert session.scalar(select(func.count()).select_from(WalletTransaction)) == 0
        assert session.scalar(select(func.count()).select_from(AuditLog)) == 0
        assert session.scalar(select(func.count()).select_from(IdempotencyRequest)) == 0
        assert session.get(BotOutbox, pending_id).status == "pending"
