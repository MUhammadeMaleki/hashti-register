import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from datetime import time as dt_time

import pytest
from test_management import management_environment  # noqa: F401

from app.bot.fsm import BotState, locked_conversation
from app.bot.keyboards import (
    event_detail_keyboard,
    events_list_keyboard,
    group_edit_members_keyboard,
    group_review_keyboard,
    link_method_keyboard,
    main_menu_keyboard,
    new_guest_confirm_keyboard,
    payment_confirm_keyboard,
    payment_events_keyboard,
    payment_review_keyboard,
    reject_reason_keyboard,
    settle_confirm_keyboard,
    share_contact_reply_keyboard,
    unlink_menu_keyboard,
    wallet_registrations_keyboard,
)
from app.bot.messages import (
    format_card_payment_instructions,
    format_event_detail,
    format_events_list_message,
    format_group_draft_summary,
    format_group_registration_result,
    format_jalali_date,
    format_registration_finance_detail,
    format_wallet_overview,
    format_welcome_message,
)
from app.core.database import build_session_factory
from app.services.bot_links import BotLinkError, consume_link_code


def test_fsm_concurrency_serializes_two_independent_sessions_with_row_lock(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    gate = threading.Barrier(2)
    timeline: list[str] = []
    timeline_lock = threading.Lock()

    # Pre-seed the conversation row so both threads contend on the exact same row lock.
    with locked_conversation(factory, platform="telegram", chat_id=16001) as (_, handle):
        handle.set_state(BotState.REG_REVIEW_GROUP, {"count": 0})

    def worker(name: str):
        gate.wait()
        with locked_conversation(factory, platform="telegram", chat_id=16001) as (_, handle):
            with timeline_lock:
                timeline.append(f"{name}:enter")
            current = int(handle.payload.get("count", 0))
            time.sleep(0.15)
            handle.update_payload(count=current + 1)
            with timeline_lock:
                timeline.append(f"{name}:exit")

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(worker, "u1")
        f2 = pool.submit(worker, "u2")
        f1.result(timeout=15)
        f2.result(timeout=15)

    # Strict serialization: the second worker can only enter after the first exits.
    assert timeline in (
        ["u1:enter", "u1:exit", "u2:enter", "u2:exit"],
        ["u2:enter", "u2:exit", "u1:enter", "u1:exit"],
    )
    with locked_conversation(factory, platform="telegram", chat_id=16001) as (_, handle):
        assert handle.payload["count"] == 2


def test_fsm_nonce_expiry_and_rate_limit_preservation_across_cancel_and_reset(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    base_time = datetime.now(UTC)

    # Accumulate 5 failed Bale link code attempts.
    with factory() as session:
        for idx in range(5):
            with pytest.raises(BotLinkError) as err:
                consume_link_code(
                    session,
                    platform="bale",
                    raw_code=f"BADCODE{idx}",
                    platform_user_id=16002,
                    platform_chat_id=16002,
                )
            assert err.value.code == "token_invalid"

    # Start a flow with flow_nonce; verify wrong nonce is rejected without changing state.
    with locked_conversation(
        factory, platform="bale", chat_id=16002, now_fn=lambda: base_time
    ) as (_, handle):
        nonce = handle.set_state(
            BotState.REG_REVIEW_GROUP, {"event_id": 10}, generate_nonce=True
        )
        assert nonce is not None and len(nonce) == 8
        assert handle.verify_nonce("00000000") is False
        assert handle.state == BotState.REG_REVIEW_GROUP
        assert handle.verify_nonce(nonce) is True

    # Cancel / reset to IDLE MUST preserve the 5 failed code attempts & window timestamp.
    with locked_conversation(
        factory, platform="bale", chat_id=16002, now_fn=lambda: base_time
    ) as (_, handle):
        handle.reset_to_idle()
        assert handle.state == BotState.IDLE
        assert handle.flow_nonce is None
        assert handle.payload == {}
        assert handle.link_code_failed_attempts == 5
        assert handle.link_code_window_started_at is not None

    # Letting a new flow expire (>30 min) auto-resets FSM while STILL preserving rate limit.
    with locked_conversation(
        factory, platform="bale", chat_id=16002, now_fn=lambda: base_time
    ) as (_, handle):
        handle.set_state(BotState.PAY_CONFIRM, {"amount": 500}, generate_nonce=True)

    after_31m = base_time + timedelta(minutes=31)
    with locked_conversation(
        factory, platform="bale", chat_id=16002, now_fn=lambda: after_31m
    ) as (_, handle):
        assert handle.was_expired is True
        assert handle.state == BotState.IDLE
        assert handle.flow_nonce is None
        assert handle.payload == {}
        assert handle.link_code_failed_attempts == 5
        assert handle.link_code_window_started_at is not None

    # Rate limit is still enforced within the real 15-minute window.
    with factory() as session, pytest.raises(BotLinkError) as limited:
        consume_link_code(
            session,
            platform="bale",
            raw_code="ANYCODE1",
            platform_user_id=16002,
            platform_chat_id=16002,
        )
    assert limited.value.code == "link_code_rate_limited"


def test_persian_messages_jalali_dates_and_keyboard_callback_limits():
    assert format_jalali_date(date(2026, 3, 21)) == "۱ فروردین ۱۴۰۵"
    assert format_jalali_date(None) == "اعلام بعدی"
    event_list = format_events_list_message(
        [{"event_number": 42, "title": "شب شعر"}]
    )
    assert "هشتی‌های آینده" in event_list
    assert "هشتی ۴۲ — شب شعر" in event_list

    detail = format_event_detail(
        event_number=42,
        title="شب شعر",
        time_mode="exact",
        event_date=date(2026, 3, 21),
        start_time=dt_time(18, 30),
        time_text=None,
        location_mode="exact",
        location_title="خانه هشتی",
        location_address="تهران",
        entry_fee=150000,
        description="گفتگویی صمیمی درباره شعر معاصر و تجربه خوانش جمعی.",
        public_note="ظرفیت محدود",
    )
    assert "هشتی ۴۲ — شب شعر" in detail
    assert "۱ فروردین ۱۴۰۵ — ساعت ۱۸:۳۰" in detail
    assert "خانه هشتی — تهران" in detail
    assert "۱۵۰٬۰۰۰ تومان" in detail
    assert "گفتگویی صمیمی درباره شعر معاصر" in detail
    assert "از دکمه‌های زیر ثبت‌نام کن" in detail

    tba_detail = format_event_detail(
        event_number=43,
        title="نشست کتاب",
        time_mode="approximate",
        event_date=None,
        start_time=None,
        time_text="اواخر فروردین",
        location_mode="tba",
    )
    assert "اواخر فروردین" in tba_detail
    assert "مکان: اعلام بعدی" in tba_detail

    assert "هر دو متصل" in format_welcome_message(is_guest_linked=True, is_staff_linked=True)
    assert "اتصال حساب" in format_welcome_message(
        is_guest_linked=False, is_staff_linked=False
    )
    assert "پیگیری کیف پول" in format_welcome_message(
        is_guest_linked=True, is_staff_linked=False
    )
    assert "حساب دبیر/مدیرت" in format_welcome_message(
        is_guest_linked=False, is_staff_linked=True
    )
    members = [{"first_name": "سارا", "last_name": "رضایی", "phone": "09120001601"}]
    assert "سارا رضایی" in format_group_draft_summary(42, "شب شعر", members)
    res_text = format_group_registration_result(
        42, "شب شعر", members, [{"index": 0, "status": "created", "registration_id": 1}]
    )
    assert "✅" in res_text
    assert "تو هشتی می‌بینیمت ☕" in res_text
    card_instructions = format_card_payment_instructions(
        card_number="6037-9911", card_holder="هشتی", event_number=42, event_title="شب شعر"
    )
    assert "<code>6037-9911</code>" in card_instructions
    assert "💳 شماره کارت هشتی" in card_instructions
    overview = format_wallet_overview(
        balance=100000,
        registrations=[
            {
                "id": 1,
                "event_number": 42,
                "event_title": "شب شعر",
                "status": "active",
                "attendance": "present",
                "debt": 150000,
            }
        ],
    )
    assert "۱۰۰٬۰۰۰ تومان" in overview and "حاضر" in overview
    fin_detail = format_registration_finance_detail(
        balance=100000,
        card_number="6037991122223333",
        card_holder="محمد ملکی",
        reg={
            "event_number": 42,
            "event_title": "شب شعر",
            "status": "active",
            "is_cancelled": False,
            "attendance": "present",
            "active_charges": 200000,
            "active_discounts": 50000,
            "active_settlements": 0,
            "debt": 150000,
        },
    )
    assert "حداکثر مبلغ قابل تسویه از کیف پول: ۱۰۰٬۰۰۰ تومان" in fin_detail
    assert "<code>6037991122223333</code>" in fin_detail
    assert "👤 به نام: محمد ملکی" in fin_detail
    detail_kb = event_detail_keyboard(99)["inline_keyboard"]
    assert detail_kb[0][0]["text"] == "👤 فقط خودم"
    assert detail_kb[0][1]["text"] == "👥 خودم و همراهانم"
    assert detail_kb[0][0]["callback_data"] == "rg:single:99"
    assert detail_kb[0][1]["callback_data"] == "rg:group:99"

    # Long titles are truncated on buttons so they never overflow mobile screens.
    long_title = "یک عنوان بسیار بسیار طولانی برای آزمایش کوتاه‌سازی دکمه"
    long_kb = events_list_keyboard([{"id": 9, "event_number": 12, "title": long_title}])
    btn_text = long_kb["inline_keyboard"][0][0]["text"]
    assert btn_text.startswith("هشتی ۱۲ — ")
    assert btn_text.endswith("…")
    assert len(btn_text) <= 42

    # Validate keyboards & verify every callback_data fits within Telegram's 64-byte limit.
    keyboards = [
        main_menu_keyboard(is_guest_linked=True, is_staff_linked=True),
        main_menu_keyboard(is_guest_linked=False, is_staff_linked=False),
        link_method_keyboard(platform="telegram"),
        link_method_keyboard(platform="bale"),
        new_guest_confirm_keyboard("a1b2c3d4"),
        unlink_menu_keyboard(has_guest_link=True, has_user_link=True),
        events_list_keyboard([{"id": 99, "event_number": 42, "title": "شب شعر"}]),
        event_detail_keyboard(99),
        group_review_keyboard("a1b2c3d4", can_add_more=True, member_count=1),
        group_edit_members_keyboard(members, "a1b2c3d4"),
        payment_events_keyboard([{"event_id": 99, "event_number": 42, "event_title": "شب شعر"}]),
        payment_confirm_keyboard("a1b2c3d4"),
        payment_review_keyboard(123456),
        reject_reason_keyboard(123456, "a1b2c3d4"),
        wallet_registrations_keyboard([{"id": 77, "event_number": 42, "debt": 150000}]),
        settle_confirm_keyboard(77, "a1b2c3d4", payable_amount=100000),
    ]
    for kb in keyboards:
        for row in kb["inline_keyboard"]:
            for button in row:
                data = button["callback_data"]
                assert len(data.encode("utf-8")) <= 64, data

    # Bale offers secure code entry (Phase 0) + Share Contact; Telegram offers web link.
    bale_callbacks = {
        btn["callback_data"]
        for row in link_method_keyboard(platform="bale")["inline_keyboard"]
        for btn in row
    }
    tg_callbacks = {
        btn["callback_data"]
        for row in link_method_keyboard(platform="telegram")["inline_keyboard"]
        for btn in row
    }
    assert "lk:code" in bale_callbacks and "lk:contact" in bale_callbacks
    assert "lk:web_help" in tg_callbacks and "lk:contact" in tg_callbacks
    assert share_contact_reply_keyboard()["keyboard"][0][0]["request_contact"] is True
