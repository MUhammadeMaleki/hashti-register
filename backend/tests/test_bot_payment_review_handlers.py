from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier

from sqlalchemy import func, select
from test_bot_registration_handlers import FlowRunner, RecordingPlatformClient, _find_cb
from test_management import management_environment  # noqa: F401

from app.bot import Platform
from app.bot.clients.base import BotDeliveryError
from app.bot.fsm import BotState
from app.bot.messages import ERROR_MESSAGES
from app.bot.router import UpdateResult, process_update
from app.core.database import build_session_factory
from app.models import (
    AuditLog,
    BotConversation,
    BotLink,
    BotOutbox,
    Event,
    EventCharge,
    EventSecretary,
    Guest,
    PaymentSubmission,
    Registration,
    User,
    Wallet,
    WalletTransaction,
)
from app.services.auth import Actor
from app.services.finance import FinanceError, registration_finance
from app.services.payment_review import review_payment


class ReviewSpyClient(RecordingPlatformClient):
    def __init__(self, platform: Platform, *, fail_clear: bool = False):
        super().__init__(platform)
        self.cleared: list[tuple[int, int]] = []
        self.fail_clear = fail_clear

    def clear_reply_markup(self, chat_id: int, message_id: int) -> None:
        self.cleared.append((chat_id, message_id))
        if self.fail_clear:
            raise BotDeliveryError("message_not_modified", permanent=True, status_code=400)


def _cb_with_msg(uid: int, user_id: int, data: str, message_id: int) -> dict:
    return {
        "update_id": uid,
        "callback_query": {
            "id": f"cb-{uid}",
            "from": {"id": user_id},
            "data": data,
            "message": {"message_id": message_id, "chat": {"id": user_id, "type": "private"}},
        },
    }


def test_bot_approve_and_reject_with_optional_reason_dual_role_and_outbox(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    tg_client = ReviewSpyClient("telegram")
    bale_client = ReviewSpyClient("bale")

    sec_chat = 8100
    dual_chat = 8200

    with factory() as session, session.begin():
        sec = User(
            username="sec_rev",
            password_hash="x",
            full_name="دبیر بررسی",
            role="secretary",
            is_active=True,
        )
        boss = User(
            username="boss_rev",
            password_hash="x",
            full_name="مدیر دوگانه",
            role="super_admin",
            is_active=True,
        )
        guest = Guest(first_name="مهمان", last_name="پرداخت", phone="09128100100")
        ev = Event(event_number=601, title="هشتی بررسی", registration_status="closed")
        session.add_all([sec, boss, guest, ev])
        session.flush()

        session.add(Wallet(guest_id=guest.id, balance=0))
        session.add(EventSecretary(event_id=ev.id, user_id=sec.id))
        reg = Registration(event_id=ev.id, guest_id=guest.id, status="active", source="telegram")
        session.add(reg)
        session.flush()
        session.add(
            EventCharge(
                registration_id=reg.id,
                type="order",
                description="سفارش",
                amount=120_000,
                created_by=boss.id,
            )
        )
        session.add_all(
            [
                BotLink(
                    platform="telegram",
                    platform_user_id=sec_chat,
                    platform_chat_id=sec_chat,
                    actor_type="user",
                    user_id=sec.id,
                    linked_via="web_token",
                ),
                BotLink(
                    platform="bale",
                    platform_user_id=dual_chat,
                    platform_chat_id=dual_chat,
                    actor_type="user",
                    user_id=boss.id,
                    linked_via="web_token",
                ),
                BotLink(
                    platform="telegram",
                    platform_user_id=99810,
                    platform_chat_id=99810,
                    actor_type="guest",
                    guest_id=guest.id,
                    linked_via="share_contact",
                ),
            ]
        )
        p1 = PaymentSubmission(
            guest_id=guest.id,
            event_id=ev.id,
            amount=150_000,
            tracking_code="P1",
            idempotency_key="p1-key",
            source="telegram",
        )
        p2 = PaymentSubmission(
            guest_id=guest.id,
            event_id=ev.id,
            amount=80_000,
            tracking_code="P2",
            idempotency_key="p2-key",
            source="bale",
        )
        p3 = PaymentSubmission(
            guest_id=guest.id,
            event_id=ev.id,
            amount=60_000,
            tracking_code="P3",
            idempotency_key="p3-key",
            source="bale",
        )
        session.add_all([p1, p2, p3])
        session.flush()
        # Seed dual-role user with an active registration draft AND Bale rate-limit attempts.
        session.add(
            BotConversation(
                platform="bale",
                chat_id=dual_chat,
                state=BotState.REG_FIRST_NAME,
                payload_json={"event_id": ev.id},
                expires_at=datetime.now(UTC).replace(year=2099),
                link_code_failed_attempts=2,
                link_code_window_started_at=datetime.now(UTC),
            )
        )
        p1_id, p2_id, p3_id = p1.id, p2.id, p3.id
        guest_id, reg_id = guest.id, reg.id

    # 1) Approval tops up once and settles this registration's current debt.
    assert (
        process_update(
            factory,
            platform="telegram",
            raw_update=_cb_with_msg(1, sec_chat, f"pr:ok:{p1_id}", message_id=777),
            client=tg_client,
        )
        == UpdateResult.PROCESSED
    )
    assert "با موفقیت تأیید شد" in tg_client.messages[-1]["text"]
    assert "۳۰٬۰۰۰ تومان" in tg_client.messages[-1]["text"]
    assert "۱۲۰٬۰۰۰ تومان" in tg_client.messages[-1]["text"]
    assert (sec_chat, 777) in tg_client.cleared

    # Re-clicking pr:ok by the SAME secretary is idempotent (zero duplicate topup).
    assert (
        process_update(
            factory,
            platform="telegram",
            raw_update=_cb_with_msg(2, sec_chat, f"pr:ok:{p1_id}", message_id=777),
            client=tg_client,
        )
        == UpdateResult.PROCESSED
    )

    with factory() as session:
        assert session.scalar(select(Wallet.balance).where(Wallet.guest_id == guest_id)) == 30_000
        txs = session.scalars(
            select(WalletTransaction).where(WalletTransaction.payment_submission_id == p1_id)
        ).all()
        assert len(txs) == 1
        assert registration_finance(session, reg_id).debt == 0
        audit = session.scalar(select(AuditLog).where(AuditLog.action == "payment.approve"))
        assert audit is not None and audit.metadata_json["channel"] == "telegram"
        reviewed_outbox = session.scalar(
            select(BotOutbox).where(
                BotOutbox.event_type == "payment_reviewed",
                BotOutbox.ref_entity_id == p1_id,
            )
        )
        assert reviewed_outbox is not None

    # 2) Dual-role staff clicks pr:no:{p2_id} on Bale -> cancels draft, preserves rate-limit!
    assert (
        process_update(
            factory,
            platform="bale",
            raw_update=_cb_with_msg(10, dual_chat, f"pr:no:{p2_id}", message_id=888),
            client=bale_client,
        )
        == UpdateResult.PROCESSED
    )
    assert "گفتگوی ناتمام قبلیت لغو شد" in bale_client.messages[-1]["text"]
    with factory() as session:
        conv = session.scalar(
            select(BotConversation).where(
                BotConversation.platform == "bale", BotConversation.chat_id == dual_chat
            )
        )
        assert conv is not None
        assert conv.state == BotState.REVIEW_REJECT_REASON
        assert conv.link_code_failed_attempts == 2

    # Type reject reason -> rejects p2, clears source message buttons, preserves wallet balance.
    bale_bot = FlowRunner(factory, bale_client, chat_id=dual_chat, start_uid=11)
    assert bale_bot.msg("مبلغ با رسید مطابقت ندارد") == UpdateResult.PROCESSED
    assert "رد شد" in bale_client.messages[-1]["text"]
    assert "مبلغ با رسید مطابقت ندارد" in bale_client.messages[-1]["text"]
    assert (dual_chat, 888) in bale_client.cleared

    with factory() as session:
        row_p2 = session.get(PaymentSubmission, p2_id)
        assert row_p2 is not None
        assert row_p2.status == "rejected"
        assert row_p2.reject_reason == "مبلغ با رسید مطابقت ندارد"
        assert session.scalar(select(Wallet.balance).where(Wallet.guest_id == guest_id)) == 30_000
        rej_outbox = session.scalar(
            select(BotOutbox).where(
                BotOutbox.event_type == "payment_reviewed",
                BotOutbox.ref_entity_id == p2_id,
            )
        )
        assert rej_outbox is not None
        assert rej_outbox.payload_json["reject_reason"] == "مبلغ با رسید مطابقت ندارد"

    # 3) Reject p3 WITHOUT reason via pr:nr:{p3_id}:{nonce}, then stale click ignored.
    assert (
        process_update(
            factory,
            platform="bale",
            raw_update=_cb_with_msg(20, dual_chat, f"pr:no:{p3_id}", message_id=999),
            client=bale_client,
        )
        == UpdateResult.PROCESSED
    )
    no_reason_cb = _find_cb(bale_client.messages[-1], f"pr:nr:{p3_id}:")
    assert bale_bot.cb(no_reason_cb) == UpdateResult.PROCESSED
    assert "بدون دلیل" in bale_client.messages[-1]["text"]
    assert (dual_chat, 999) in bale_client.cleared

    with factory() as session:
        row_p3 = session.get(PaymentSubmission, p3_id)
        assert row_p3 is not None
        assert row_p3.status == "rejected"
        assert row_p3.reject_reason is None

    # Stale pr:nr callback returns stale_button.
    assert bale_bot.cb(no_reason_cb) == UpdateResult.PROCESSED
    assert bale_client.callbacks[-1]["text"] == ERROR_MESSAGES["stale_button"]


def test_bot_review_live_authorization_and_stale_button_best_effort_clear(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    # fail_clear=True verifies Best-Effort Clear never breaks update processing!
    client = ReviewSpyClient("telegram", fail_clear=True)

    unlinked_chat = 8301
    other_sec_chat = 8302
    inactive_sec_chat = 8303
    boss_chat = 8304

    with factory() as session, session.begin():
        other_sec = User(
            username="other_sec",
            password_hash="x",
            full_name="دبیر دیگر",
            role="secretary",
            is_active=True,
        )
        inactive_sec = User(
            username="inactive_sec",
            password_hash="x",
            full_name="دبیر غیرفعال",
            role="secretary",
            is_active=False,
        )
        boss = User(
            username="boss_auth",
            password_hash="x",
            full_name="مدیر کل",
            role="super_admin",
            is_active=True,
        )
        guest = Guest(first_name="زهرا", last_name="موسوی", phone="09128300300")
        ev = Event(event_number=602, title="هشتی مجوز", registration_status="closed")
        session.add_all([other_sec, inactive_sec, boss, guest, ev])
        session.flush()
        session.add(Wallet(guest_id=guest.id, balance=0))
        session.add(EventSecretary(event_id=ev.id, user_id=inactive_sec.id))
        session.add_all(
            [
                BotLink(
                    platform="telegram",
                    platform_user_id=other_sec_chat,
                    platform_chat_id=other_sec_chat,
                    actor_type="user",
                    user_id=other_sec.id,
                    linked_via="web_token",
                ),
                BotLink(
                    platform="telegram",
                    platform_user_id=inactive_sec_chat,
                    platform_chat_id=inactive_sec_chat,
                    actor_type="user",
                    user_id=inactive_sec.id,
                    linked_via="web_token",
                ),
                BotLink(
                    platform="telegram",
                    platform_user_id=boss_chat,
                    platform_chat_id=boss_chat,
                    actor_type="user",
                    user_id=boss.id,
                    linked_via="web_token",
                ),
            ]
        )
        payment = PaymentSubmission(
            guest_id=guest.id,
            event_id=ev.id,
            amount=95_000,
            tracking_code="AUTH-1",
            idempotency_key="auth-1",
            source="web",
        )
        session.add(payment)
        session.flush()
        payment_id = payment.id
        boss_id = boss.id

    # 1) Unlinked user blocked.
    assert (
        process_update(
            factory,
            platform="telegram",
            raw_update=_cb_with_msg(1, unlinked_chat, f"pr:ok:{payment_id}", 101),
            client=client,
        )
        == UpdateResult.PROCESSED
    )
    assert "شمارهٔ خودت رو با دکمهٔ پایین بفرست" in client.messages[-1]["text"]

    # 2) Unassigned secretary blocked on both approve and reject.
    assert (
        process_update(
            factory,
            platform="telegram",
            raw_update=_cb_with_msg(2, other_sec_chat, f"pr:ok:{payment_id}", 102),
            client=client,
        )
        == UpdateResult.PROCESSED
    )
    assert "اجازهٔ بررسی" in client.messages[-1]["text"]
    assert (
        process_update(
            factory,
            platform="telegram",
            raw_update=_cb_with_msg(3, other_sec_chat, f"pr:no:{payment_id}", 102),
            client=client,
        )
        == UpdateResult.PROCESSED
    )
    assert "اجازهٔ بررسی" in client.messages[-1]["text"]

    # 3) Inactive secretary blocked immediately.
    assert (
        process_update(
            factory,
            platform="telegram",
            raw_update=_cb_with_msg(4, inactive_sec_chat, f"pr:ok:{payment_id}", 103),
            client=client,
        )
        == UpdateResult.PROCESSED
    )
    assert "شمارهٔ خودت رو با دکمهٔ پایین بفرست" in client.messages[-1]["text"]

    # 4) Payment gets rejected on web -> stale bot approve click reports final status & clears!
    with factory() as session:
        review_payment(
            session,
            payment_id=payment_id,
            approve=False,
            reason="تصویر ناخوانا",
            actor=Actor(type="user", id=boss_id, session_id=1, role="super_admin"),
            key="web-reject-first",
            channel="web",
        )

    assert (
        process_update(
            factory,
            platform="telegram",
            raw_update=_cb_with_msg(5, boss_chat, f"pr:ok:{payment_id}", 555),
            client=client,
        )
        == UpdateResult.PROCESSED
    )
    assert ERROR_MESSAGES["payment_already_reviewed"] in client.messages[-1]["text"]
    assert "ردشده" in client.messages[-1]["text"]
    assert "تصویر ناخوانا" in client.messages[-1]["text"]
    assert (boss_chat, 555) in client.cleared


def test_concurrent_web_and_bot_payment_approval_race_single_topup(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    bot_client = ReviewSpyClient("telegram")
    bot_chat = 8500

    with factory() as session, session.begin():
        web_boss = User(
            username="web_boss",
            password_hash="x",
            full_name="مدیر وب",
            role="super_admin",
            is_active=True,
        )
        bot_boss = User(
            username="bot_boss",
            password_hash="x",
            full_name="مدیر ربات",
            role="super_admin",
            is_active=True,
        )
        guest = Guest(first_name="مسابقه", last_name="تست", phone="09128500500")
        ev = Event(event_number=603, title="هشتی هم‌زمان", registration_status="closed")
        session.add_all([web_boss, bot_boss, guest, ev])
        session.flush()
        session.add(Wallet(guest_id=guest.id, balance=0))
        session.add_all(
            [
                BotLink(
                    platform="telegram",
                    platform_user_id=bot_chat,
                    platform_chat_id=bot_chat,
                    actor_type="user",
                    user_id=bot_boss.id,
                    linked_via="web_token",
                ),
                BotLink(
                    platform="telegram",
                    platform_user_id=99850,
                    platform_chat_id=99850,
                    actor_type="guest",
                    guest_id=guest.id,
                    linked_via="share_contact",
                ),
            ]
        )
        payment = PaymentSubmission(
            guest_id=guest.id,
            event_id=ev.id,
            amount=300_000,
            tracking_code="RACE-1",
            idempotency_key="race-1",
            source="telegram",
        )
        session.add(payment)
        session.flush()
        payment_id = payment.id
        web_boss_id = web_boss.id
        guest_id = guest.id

    gate = Barrier(2)

    def approve_from_web() -> str:
        with factory() as session:
            gate.wait()
            try:
                review_payment(
                    session,
                    payment_id=payment_id,
                    approve=True,
                    reason=None,
                    actor=Actor(type="user", id=web_boss_id, session_id=1, role="super_admin"),
                    key="web-race-approve",
                    channel="web",
                )
                return "approved"
            except FinanceError as error:
                return error.code

    def approve_from_bot() -> UpdateResult:
        gate.wait()
        return process_update(
            factory,
            platform="telegram",
            raw_update=_cb_with_msg(901, bot_chat, f"pr:ok:{payment_id}", 901),
            client=bot_client,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_web = pool.submit(approve_from_web)
        f_bot = pool.submit(approve_from_bot)
        web_res = f_web.result(timeout=15)
        bot_res = f_bot.result(timeout=15)

    assert bot_res == UpdateResult.PROCESSED
    assert web_res in {"approved", "payment_already_reviewed"}
    if web_res == "approved":
        assert ERROR_MESSAGES["payment_already_reviewed"] in bot_client.messages[-1]["text"]
    else:
        assert "با موفقیت تأیید شد" in bot_client.messages[-1]["text"]
    assert (bot_chat, 901) in bot_client.cleared

    # Crucial financial invariants: EXACTLY ONE topup, ONE audit, ONE guest notification!
    with factory() as session:
        assert session.scalar(select(Wallet.balance).where(Wallet.guest_id == guest_id)) == 300_000
        topups = session.scalars(
            select(WalletTransaction).where(WalletTransaction.payment_submission_id == payment_id)
        ).all()
        assert len(topups) == 1
        assert topups[0].type == "topup" and topups[0].amount == 300_000
        assert (
            session.scalar(
                select(func.count()).select_from(AuditLog).where(
                    AuditLog.action == "payment.approve"
                )
            )
            == 1
        )
        guest_notifs = session.scalars(
            select(BotOutbox).where(
                BotOutbox.event_type == "payment_reviewed",
                BotOutbox.ref_entity_id == payment_id,
            )
        ).all()
        assert len(guest_notifs) == 1
