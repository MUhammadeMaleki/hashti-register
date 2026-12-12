from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier

from sqlalchemy import func, select
from test_bot_registration_handlers import FlowRunner, RecordingPlatformClient, _find_cb
from test_bot_start_link_handlers import cb_update, inline_callbacks
from test_management import management_environment  # noqa: F401

from app.bot.messages import ERROR_MESSAGES
from app.bot.router import UpdateResult, process_update
from app.core.database import build_session_factory
from app.models import (
    AuditLog,
    BotLink,
    Event,
    EventCharge,
    EventDiscount,
    Guest,
    GuestAccount,
    PaymentSubmission,
    Registration,
    User,
    Wallet,
    WalletTransaction,
)
from app.services.actor import web_guest_context
from app.services.finance import FinanceError, registration_finance
from app.services.settlements import settle_registration


def _seed_wallet_balance(session, wallet: Wallet, amount: int, key: str, actor_id: int) -> None:
    wallet.balance += amount
    session.add(
        WalletTransaction(
            wallet_id=wallet.id,
            type="manual_adjust",
            amount=amount,
            actor_type="user",
            actor_id=actor_id,
            idempotency_key=key,
            note="شارژ تست",
        )
    )


def test_wallet_overview_with_discounts_receipts_partial_and_full_settlement_no_web_account(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    client = RecordingPlatformClient("telegram")
    chat_id = 9100
    bot = FlowRunner(factory, client, chat_id=chat_id, start_uid=1)

    with factory() as session, session.begin():
        admin = User(
            username="admin_wl",
            password_hash="x",
            full_name="مدیر مالی",
            role="super_admin",
            is_active=True,
        )
        guest = Guest(first_name="آرش", last_name="نادری", phone="09129100100")
        ev1 = Event(event_number=701, title="هشتی اول", registration_status="closed")
        ev2 = Event(event_number=702, title="هشتی لغوشده ثبت‌نام", registration_status="open")
        session.add_all([admin, guest, ev1, ev2])
        session.flush()

        wallet = Wallet(guest_id=guest.id, balance=0)
        session.add(wallet)
        session.flush()
        _seed_wallet_balance(session, wallet, 100_000, "seed-topup-1", admin.id)

        link = BotLink(
            platform="telegram",
            platform_user_id=chat_id,
            platform_chat_id=chat_id,
            actor_type="guest",
            guest_id=guest.id,
            linked_via="share_contact",
        )
        reg1 = Registration(
            event_id=ev1.id,
            guest_id=guest.id,
            status="active",
            attendance="present",
            source="telegram",
        )
        reg2 = Registration(
            event_id=ev2.id,
            guest_id=guest.id,
            status="cancelled",
            attendance="pending",
            source="telegram",
        )
        session.add_all([link, reg1, reg2])
        session.flush()

        session.add(
            EventCharge(
                registration_id=reg1.id,
                type="order",
                description="سفارش",
                amount=200_000,
                created_by=admin.id,
            )
        )
        session.add(
            EventDiscount(
                registration_id=reg1.id,
                amount=50_000,
                reason="تخفیف دانشجویی",
                actor_id=admin.id,
                idempotency_key="disc-701",
            )
        )
        session.add(
            PaymentSubmission(
                guest_id=guest.id,
                event_id=ev1.id,
                amount=75_000,
                tracking_code="REJ-1",
                status="rejected",
                reject_reason="کد پیگیری تکراری",
                reviewed_by=admin.id,
                reviewed_at=datetime.now(UTC),
                idempotency_key="pay-rej-1",
                source="telegram",
            )
        )
        wallet_id, reg1_id, reg2_id, admin_id = (
            wallet.id,
            reg1.id,
            reg2.id,
            admin.id,
        )

    # 1) wl:menu shows wallet balance, registrations (active + cancelled), and rejected receipt.
    assert bot.cb("wl:menu") == UpdateResult.PROCESSED
    overview = client.messages[-1]["text"]
    assert "۱۰۰٬۰۰۰ تومان" in overview
    assert "هشتی ۷۰۱ — هشتی اول" in overview
    assert "حاضر" in overview
    assert "بدهی: ۱۵۰٬۰۰۰ تومان" in overview
    assert "لغوشده" in overview
    assert "کد پیگیری تکراری" in overview

    # 2) Cancelled registration has NO settle button.
    assert bot.cb(f"st:show:{reg2_id}") == UpdateResult.PROCESSED
    assert not any(cb.startswith("st:ok:") for cb in inline_callbacks(client.messages[-1]))

    # 3) Active reg1: debt=150,000, balance=100,000 -> partial min(debt, balance)=100,000.
    assert bot.cb(f"st:show:{reg1_id}") == UpdateResult.PROCESSED
    detail_msg = client.messages[-1]
    assert "تخفیف‌های فعال: ۵۰٬۰۰۰ تومان" in detail_msg["text"]
    assert "ماندهٔ بدهی: ۱۵۰٬۰۰۰ تومان" in detail_msg["text"]
    assert "حداکثر مبلغ قابل تسویه از کیف پول: ۱۰۰٬۰۰۰ تومان" in detail_msg["text"]
    settle_cb = _find_cb(detail_msg, f"st:ok:{reg1_id}:")

    # Execute partial settlement.
    assert bot.cb(settle_cb) == UpdateResult.PROCESSED
    assert "مبلغ تسویه‌شده: ۱۰۰٬۰۰۰ تومان" in client.messages[-1]["text"]
    assert "ماندهٔ بدهی این هشتی: ۵۰٬۰۰۰ تومان" in client.messages[-1]["text"]
    assert "موجودی جدید کیف پول: ۰ تومان" in client.messages[-1]["text"]

    # Replay / double-click on same nonce is rejected as stale_button.
    assert bot.cb(settle_cb) == UpdateResult.PROCESSED
    assert client.callbacks[-1]["text"] == ERROR_MESSAGES["stale_button"]

    with factory() as session:
        assert session.get(Wallet, wallet_id).balance == 0
        assert registration_finance(session, reg1_id).debt == 50_000
        audit = session.scalar(select(AuditLog).where(AuditLog.action == "registration.settled"))
        assert audit is not None
        assert audit.actor_type == "bot_guest"
        assert audit.metadata_json["channel"] == "telegram"
        assert session.scalar(select(func.count()).select_from(GuestAccount)) == 0

    # 4) With zero balance, st:show offers NO settle button and explains zero balance.
    assert bot.cb(f"st:show:{reg1_id}") == UpdateResult.PROCESSED
    assert "کیف پولت فعلاً خالیه" in client.messages[-1]["text"]
    assert not any(cb.startswith("st:ok:") for cb in inline_callbacks(client.messages[-1]))

    # 5) Topup 200,000 -> st:show offers exact remaining 50,000 -> full settlement leaves debt=0!
    with factory() as session, session.begin():
        wallet_row = session.get(Wallet, wallet_id)
        assert wallet_row is not None
        _seed_wallet_balance(session, wallet_row, 200_000, "seed-topup-2", admin_id)

    assert bot.cb(f"st:show:{reg1_id}") == UpdateResult.PROCESSED
    assert "حداکثر مبلغ قابل تسویه از کیف پول: ۵۰٬۰۰۰ تومان" in client.messages[-1]["text"]
    settle_cb2 = _find_cb(client.messages[-1], f"st:ok:{reg1_id}:")
    assert bot.cb(settle_cb2) == UpdateResult.PROCESSED
    assert "بدهی این هشتی کامل تسویه شد" in client.messages[-1]["text"]
    assert "موجودی جدید کیف پول: ۱۵۰٬۰۰۰ تومان" in client.messages[-1]["text"]

    # 6) With zero debt, st:show offers NO settle button.
    assert bot.cb(f"st:show:{reg1_id}") == UpdateResult.PROCESSED
    assert "بدهی این هشتی صفره" in client.messages[-1]["text"]
    assert not any(cb.startswith("st:ok:") for cb in inline_callbacks(client.messages[-1]))


def test_wallet_ownership_staff_only_blocked_inactive_guest_and_cancelled_event(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    client = RecordingPlatformClient("bale")

    staff_chat = 9201
    guest_a_chat = 9202
    guest_b_chat = 9203

    with factory() as session, session.begin():
        boss = User(
            username="boss_wl",
            password_hash="x",
            full_name="مدیر کل",
            role="super_admin",
            is_active=True,
        )
        guest_a = Guest(first_name="مهمان", last_name="الف", phone="09129200100")
        guest_b = Guest(first_name="مهمان", last_name="ب", phone="09129200200")
        ev_ok = Event(event_number=711, title="هشتی فعال", registration_status="closed")
        ev_cancel = Event(
            event_number=712, title="هشتی لغو", registration_status="closed", is_cancelled=True
        )
        session.add_all([boss, guest_a, guest_b, ev_ok, ev_cancel])
        session.flush()

        wa = Wallet(guest_id=guest_a.id, balance=0)
        wb = Wallet(guest_id=guest_b.id, balance=0)
        session.add_all([wa, wb])
        session.flush()
        _seed_wallet_balance(session, wa, 100_000, "seed-a", boss.id)
        _seed_wallet_balance(session, wb, 100_000, "seed-b", boss.id)

        reg_a = Registration(event_id=ev_ok.id, guest_id=guest_a.id, status="active", source="bale")
        reg_a_cancelled_ev = Registration(
            event_id=ev_cancel.id, guest_id=guest_a.id, status="active", source="bale"
        )
        session.add_all([reg_a, reg_a_cancelled_ev])
        session.flush()
        session.add_all(
            [
                EventCharge(
                    registration_id=reg_a.id,
                    type="order",
                    description="سفارش الف",
                    amount=80_000,
                    created_by=boss.id,
                ),
                EventCharge(
                    registration_id=reg_a_cancelled_ev.id,
                    type="order",
                    description="سفارش لغو",
                    amount=50_000,
                    created_by=boss.id,
                ),
                GuestAccount(
                    guest_id=guest_b.id,
                    phone=guest_b.phone,
                    password_hash="x",
                    is_active=True,
                ),
                BotLink(
                    platform="bale",
                    platform_user_id=staff_chat,
                    platform_chat_id=staff_chat,
                    actor_type="user",
                    user_id=boss.id,
                    linked_via="web_token",
                ),
                BotLink(
                    platform="bale",
                    platform_user_id=guest_a_chat,
                    platform_chat_id=guest_a_chat,
                    actor_type="guest",
                    guest_id=guest_a.id,
                    linked_via="web_token",
                ),
                BotLink(
                    platform="bale",
                    platform_user_id=guest_b_chat,
                    platform_chat_id=guest_b_chat,
                    actor_type="guest",
                    guest_id=guest_b.id,
                    linked_via="web_token",
                ),
            ]
        )
        reg_a_id = reg_a.id
        reg_a_cancel_id = reg_a_cancelled_ev.id
        guest_b_id = guest_b.id

    staff_bot = FlowRunner(factory, client, chat_id=staff_chat, start_uid=1)
    guest_a_bot = FlowRunner(factory, client, chat_id=guest_a_chat, start_uid=50)
    guest_b_bot = FlowRunner(factory, client, chat_id=guest_b_chat, start_uid=100)

    # 1) Staff-only user (no guest link) cannot access wallet or settle!
    assert staff_bot.cb("wl:menu") == UpdateResult.PROCESSED
    assert ERROR_MESSAGES["link_required"] in client.messages[-1]["text"]
    assert staff_bot.cb(f"st:show:{reg_a_id}") == UpdateResult.PROCESSED
    assert "حساب کاربریت تو ربات رو به سایت هشتی متصل کنی" in client.messages[-1]["text"]

    # 2) Guest B cannot inspect or settle Guest A's registration!
    assert guest_b_bot.cb(f"st:show:{reg_a_id}") == UpdateResult.PROCESSED
    assert "پیدا نشد" in client.messages[-1]["text"]
    assert "80,000" not in client.messages[-1]["text"]
    assert guest_b_bot.cb(f"st:ok:{reg_a_id}:deadbeef") == UpdateResult.PROCESSED
    assert client.callbacks[-1]["text"] == ERROR_MESSAGES["stale_button"]

    # 3) Cancelled event cannot be settled even if registration is active and debt > 0.
    assert guest_a_bot.cb(f"st:show:{reg_a_cancel_id}") == UpdateResult.PROCESSED
    assert not any(cb.startswith("st:ok:") for cb in inline_callbacks(client.messages[-1]))

    # 4) Inactive GuestAccount blocked on /wallet immediately.
    with factory() as session, session.begin():
        acc = session.scalar(select(GuestAccount).where(GuestAccount.guest_id == guest_b_id))
        assert acc is not None
        acc.is_active = False
    assert guest_b_bot.msg("/wallet") == UpdateResult.PROCESSED
    assert ERROR_MESSAGES["account_inactive"] in client.messages[-1]["text"]


def test_concurrent_double_click_and_web_bot_settlement_race(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    client = RecordingPlatformClient("telegram")
    chat_id = 9300
    bot = FlowRunner(factory, client, chat_id=chat_id, start_uid=1)

    with factory() as session, session.begin():
        boss = User(
            username="boss_race",
            password_hash="x",
            full_name="مدیر",
            role="super_admin",
            is_active=True,
        )
        guest = Guest(first_name="هم‌زمان", last_name="تسویه", phone="09129300300")
        ev1 = Event(event_number=721, title="هشتی کلیک تکراری", registration_status="closed")
        ev2 = Event(event_number=722, title="هشتی مسابقه وب/ربات", registration_status="closed")
        session.add_all([boss, guest, ev1, ev2])
        session.flush()

        wallet = Wallet(guest_id=guest.id, balance=0)
        session.add(wallet)
        session.flush()
        _seed_wallet_balance(session, wallet, 150_000, "seed-race-w", boss.id)

        account = GuestAccount(
            guest_id=guest.id, phone=guest.phone, password_hash="x", is_active=True
        )
        link = BotLink(
            platform="telegram",
            platform_user_id=chat_id,
            platform_chat_id=chat_id,
            actor_type="guest",
            guest_id=guest.id,
            linked_via="share_contact",
        )
        reg1 = Registration(event_id=ev1.id, guest_id=guest.id, status="active", source="telegram")
        reg2 = Registration(event_id=ev2.id, guest_id=guest.id, status="active", source="telegram")
        session.add_all([account, link, reg1, reg2])
        session.flush()
        session.add_all(
            [
                EventCharge(
                    registration_id=reg1.id,
                    type="order",
                    description="سفارش ۱",
                    amount=60_000,
                    created_by=boss.id,
                ),
                EventCharge(
                    registration_id=reg2.id,
                    type="order",
                    description="سفارش ۲",
                    amount=70_000,
                    created_by=boss.id,
                ),
            ]
        )
        reg1_id, reg2_id, wallet_id, account_id = reg1.id, reg2.id, wallet.id, account.id

    # 1) Two concurrent double-clicks on exact same st:ok:{reg1_id}:{nonce} -> only 1 deducts!
    assert bot.cb(f"st:show:{reg1_id}") == UpdateResult.PROCESSED
    settle_cb1 = _find_cb(client.messages[-1], f"st:ok:{reg1_id}:")

    gate1 = Barrier(2)

    def click(uid: int) -> UpdateResult:
        gate1.wait()
        return process_update(
            factory,
            platform="telegram",
            raw_update=cb_update(uid, chat_id, settle_cb1),
            client=client,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(click, 501)
        f2 = pool.submit(click, 502)
        assert f1.result(timeout=15) == UpdateResult.PROCESSED
        assert f2.result(timeout=15) == UpdateResult.PROCESSED

    with factory() as session:
        assert session.get(Wallet, wallet_id).balance == 90_000
        assert registration_finance(session, reg1_id).debt == 0
        txs = session.scalars(
            select(WalletTransaction).where(
                WalletTransaction.type == "settlement",
                WalletTransaction.registration_id == reg1_id,
            )
        ).all()
        assert len(txs) == 1

    # 2) Concurrent Web vs Bot settlement on reg2 (debt=70,000, balance=90,000) -> only 1 deducts!
    assert bot.cb(f"st:show:{reg2_id}") == UpdateResult.PROCESSED
    settle_cb2 = _find_cb(client.messages[-1], f"st:ok:{reg2_id}:")

    gate2 = Barrier(2)

    def settle_web() -> str:
        with factory() as session:
            web_actor = web_guest_context(session.get(GuestAccount, account_id))
            session.rollback()
            gate2.wait()
            try:
                settle_registration(
                    session,
                    registration_id=reg2_id,
                    amount=70_000,
                    actor=web_actor,
                    key="web-race-settle",
                )
                return "settled"
            except FinanceError as error:
                return error.code

    def settle_bot() -> UpdateResult:
        gate2.wait()
        return process_update(
            factory,
            platform="telegram",
            raw_update=cb_update(601, chat_id, settle_cb2),
            client=client,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        fw = pool.submit(settle_web)
        fb = pool.submit(settle_bot)
        web_outcome = fw.result(timeout=15)
        bot_outcome = fb.result(timeout=15)

    assert bot_outcome == UpdateResult.PROCESSED
    assert web_outcome in {"settled", "settlement_exceeds_debt", "insufficient_balance"}

    with factory() as session:
        assert session.get(Wallet, wallet_id).balance == 20_000
        assert registration_finance(session, reg2_id).debt == 0
        txs = session.scalars(
            select(WalletTransaction).where(
                WalletTransaction.type == "settlement",
                WalletTransaction.registration_id == reg2_id,
            )
        ).all()
        assert len(txs) == 1
