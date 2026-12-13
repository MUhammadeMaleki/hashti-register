from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from test_management import management_environment  # noqa: F401

from app.bot import Platform
from app.bot.clients.base import parse_bot_api_update
from app.bot.fsm import BotState
from app.bot.handlers.start_link import _show_link_menu
from app.bot.messages import ERROR_MESSAGES
from app.bot.router import UpdateResult, process_update
from app.core.database import build_session_factory
from app.models import BotConversation, BotLink, Guest, User, Wallet
from app.services.bot_links import (
    get_platform_user_links,
    issue_guest_link_token,
    issue_user_link_token,
)


class SpyPlatformClient:
    def __init__(self, platform: Platform):
        self.platform = platform
        self.messages: list[dict] = []
        self.photos: list[dict] = []
        self.callbacks: list[dict] = []

    def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        reply_markup: dict | None = None,
        parse_mode: str | None = None,
    ) -> int:
        self.messages.append(
            {
                "chat_id": chat_id,
                "text": text,
                "reply_markup": reply_markup,
                "parse_mode": parse_mode,
            }
        )
        return len(self.messages)

    def send_photo(
        self,
        chat_id: int,
        photo: bytes,
        *,
        filename: str = "receipt.jpg",
        caption: str | None = None,
        reply_markup: dict | None = None,
    ) -> int:
        entry = {
            "chat_id": chat_id,
            "photo": photo,
            "filename": filename,
            "caption": caption,
            "text": caption or "",
            "reply_markup": reply_markup,
        }
        self.photos.append(entry)
        self.messages.append(entry)
        return len(self.messages)

    def edit_message_text(
        self, chat_id: int, message_id: int, text: str, *, reply_markup: dict | None = None
    ) -> None:
        _ = (chat_id, message_id, text, reply_markup)

    def clear_reply_markup(self, chat_id: int, message_id: int) -> None:
        _ = (chat_id, message_id)

    def answer_callback_query(
        self, callback_query_id: str, *, text: str | None = None, show_alert: bool = False
    ) -> None:
        self.callbacks.append(
            {"id": callback_query_id, "text": text, "show_alert": show_alert}
        )

    def download_file(self, file_id: str, *, max_bytes: int = 5 * 1024 * 1024):
        _ = (file_id, max_bytes)
        return b"", None

    def normalize_update(self, raw: object):
        return parse_bot_api_update(self.platform, raw)

    def close(self) -> None:
        pass


def msg_update(uid: int, user_id: int, text: str) -> dict:
    return {
        "update_id": uid,
        "message": {
            "message_id": uid,
            "from": {"id": user_id},
            "chat": {"id": user_id, "type": "private"},
            "text": text,
        },
    }


def contact_update(uid: int, user_id: int, contact_user_id: int | None, phone: str) -> dict:
    contact: dict = {"phone_number": phone, "first_name": "تست"}
    if contact_user_id is not None:
        contact["user_id"] = contact_user_id
    return {
        "update_id": uid,
        "message": {
            "message_id": uid,
            "from": {"id": user_id},
            "chat": {"id": user_id, "type": "private"},
            "contact": contact,
        },
    }


def cb_update(uid: int, user_id: int, data: str) -> dict:
    return {
        "update_id": uid,
        "callback_query": {
            "id": f"cb-{uid}",
            "from": {"id": user_id},
            "data": data,
            "message": {"message_id": uid, "chat": {"id": user_id, "type": "private"}},
        },
    }


def inline_callbacks(message: dict) -> set[str]:
    markup = message.get("reply_markup") or {}
    return {
        btn["callback_data"]
        for row in markup.get("inline_keyboard", [])
        for btn in row
        if "callback_data" in btn
    }


def test_telegram_link_menu_explains_both_linking_paths():
    client = SpyPlatformClient("telegram")
    _show_link_menu(client, platform="telegram", chat_id=17100)

    message = client.messages[-1]
    assert "🔗 اتصال ربات به سایت هشتی" in message["text"]
    assert "ارسال شماره تماس من" in message["text"]
    assert "لینک یک‌بارمصرف" in message["text"]
    assert "شمارهٔ شبکه‌های اجتماعی‌ات" in message["text"]
    assert "حساب دبیر یا مدیر هشتی" not in message["text"]
    assert {"lk:contact", "lk:web_help"} <= inline_callbacks(message)


def test_bale_link_menu_matches_friendly_tone_with_code_flow():
    client = SpyPlatformClient("bale")
    _show_link_menu(client, platform="bale", chat_id=17101)

    message = client.messages[-1]
    assert "🔗 اتصال ربات به سایت هشتی" in message["text"]
    assert "حساب دبیر یا مدیر هشتی" not in message["text"]
    assert "شمارهٔ بله‌ات" in message["text"]
    assert "ارسال شماره تماس من" in message["text"]
    assert "کد اتصال ۸ کاراکتری" in message["text"]
    assert "ورود کد اتصال یک‌بارمصرف" in message["text"]
    assert "شمارهٔ شبکه‌های اجتماعی‌ات" in message["text"]
    assert {"lk:contact", "lk:code"} <= inline_callbacks(message)


def test_welcome_photo_sent_on_start_and_falls_back_to_text(monkeypatch):
    from app.bot.handlers import common as bot_common

    monkeypatch.setattr(bot_common, "live_role_flags", lambda *a, **kw: (False, False, None, None))

    for platform in ("telegram", "bale"):
        client = SpyPlatformClient(platform)
        bot_common.send_home_menu(
            None,  # type: ignore[arg-type]
            client,
            platform=platform,
            chat_id=17199,
            user_id=17199,
            with_welcome_photo=True,
        )
        assert len(client.photos) == 1
        assert client.photos[0]["filename"] == "welcome.jpg"
        assert len(client.photos[0]["photo"]) > 10_000
        assert "به ربات هشتی خوش اومدی" in client.photos[0]["caption"]
        assert "ev:list" not in inline_callbacks(client.photos[0])
        assert not inline_callbacks(client.photos[0])
        assert client.photos[0]["reply_markup"]["keyboard"][0][0]["request_contact"] is True

    # Fallback to text if send_photo fails.
    failing = SpyPlatformClient("bale")

    def boom(*args, **kwargs):
        raise RuntimeError("upload failed")

    monkeypatch.setattr(failing, "send_photo", boom)
    bot_common.send_home_menu(
        None,  # type: ignore[arg-type]
        failing,
        platform="bale",
        chat_id=17200,
        user_id=17200,
        with_welcome_photo=True,
    )
    assert len(failing.photos) == 0
    assert len(failing.messages) == 1
    assert "به ربات هشتی خوش اومدی" in failing.messages[0]["text"]


def test_unlinked_user_cannot_bypass_onboarding_with_commands_or_callbacks(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    client = SpyPlatformClient("telegram")
    user_id = 17210

    for update_id, raw_update in (
        (1, msg_update(1, user_id, "/hashti")),
        (2, msg_update(2, user_id, "/help")),
        (3, cb_update(3, user_id, "ev:list")),
        (4, cb_update(4, user_id, "rg:single:999")),
        (5, cb_update(5, user_id, "py:topup")),
    ):
        assert (
            process_update(
                factory,
                platform="telegram",
                raw_update=raw_update,
                client=client,
            )
            == UpdateResult.PROCESSED
        ), update_id
        message = client.messages[-1]
        assert "شمارهٔ خودت رو با دکمهٔ پایین بفرست" in message["text"]
        assert "ev:list" not in inline_callbacks(message)
        assert not inline_callbacks(message)
        assert message["reply_markup"]["keyboard"][0][0]["request_contact"] is True

    assert any(item["show_alert"] for item in client.callbacks)


def test_telegram_web_link_help_points_to_site_profile(management_environment):  # noqa: F811
    engine, _ = management_environment
    factory = build_session_factory(engine)
    client = SpyPlatformClient("telegram")

    assert (
        process_update(
            factory,
            platform="telegram",
            raw_update=cb_update(1, 17103, "lk:web_help"),
            client=client,
        )
        == UpdateResult.PROCESSED
    )
    message = client.messages[0]["text"]
    assert "صفحهٔ «حساب من» (/account)" in message
    assert "پنل مدیریت (/panel)" in message
    assert "لینک یک‌بارمصرف تلگرام رو بگیر و بازش کن" in message


def test_router_telegram_start_deep_link_dual_role_and_independent_unlink(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        staff = User(
            username="tg-dual-sec", full_name="دبیر دوگانه", password_hash="hash", role="secretary"
        )
        guest = Guest(first_name="مهمان", last_name="دوگانه", phone="09120001701")
        session.add_all([staff, guest])
        session.flush()
        session.add(Wallet(guest_id=guest.id, balance=0))
        staff_id, guest_id = staff.id, guest.id

    with factory() as session:
        guest_token = issue_guest_link_token(
            session,
            platform="telegram",
            guest_id=guest_id,
            issued_by_type="user",
            issued_by_id=staff_id,
        )
        staff_token = issue_user_link_token(session, platform="telegram", user_id=staff_id)

    client = SpyPlatformClient("telegram")
    tg_uid = 17101

    # 1. Plain /start for an unlinked user shows onboarding only.
    assert (
        process_update(
            factory, platform="telegram", raw_update=msg_update(1, tg_uid, "/start"), client=client
        )
        == UpdateResult.PROCESSED
    )
    assert len(client.messages) == 1
    assert "به ربات هشتی خوش اومدی" in client.messages[0]["text"]
    assert "شمارهٔ خودت رو با دکمهٔ پایین بفرست" in client.messages[0]["text"]
    assert "ev:list" not in inline_callbacks(client.messages[-1])
    assert not inline_callbacks(client.messages[-1])
    assert client.messages[-1]["reply_markup"]["keyboard"][0][0]["request_contact"] is True

    # 2. /start <guest_token> links guest role.
    assert (
        process_update(
            factory,
            platform="telegram",
            raw_update=msg_update(2, tg_uid, f"/start {guest_token.token}"),
            client=client,
        )
        == UpdateResult.PROCESSED
    )
    assert "حساب هشتی‌نشینی" in client.messages[-1]["text"]
    assert {"py:topup", "wl:menu", "ul:menu"} <= inline_callbacks(client.messages[-1])

    # 3. /start <staff_token> adds staff role (dual role!).
    assert (
        process_update(
            factory,
            platform="telegram",
            raw_update=msg_update(3, tg_uid, f"/start {staff_token.token}"),
            client=client,
        )
        == UpdateResult.PROCESSED
    )
    assert "هر دو متصل" in client.messages[-1]["text"]

    # 4. /unlink shows BOTH ul:guest and ul:user buttons.
    assert (
        process_update(
            factory, platform="telegram", raw_update=msg_update(4, tg_uid, "/unlink"), client=client
        )
        == UpdateResult.PROCESSED
    )
    assert {"ul:guest", "ul:user"} <= inline_callbacks(client.messages[-1])

    # 5. Clicking ul:guest unlinks ONLY guest; staff stays active.
    assert (
        process_update(
            factory, platform="telegram", raw_update=cb_update(5, tg_uid, "ul:guest"), client=client
        )
        == UpdateResult.PROCESSED
    )
    with factory() as session:
        dual = get_platform_user_links(session, platform="telegram", platform_user_id=tg_uid)
        assert dual.guest_link is None and dual.user_link is not None

    # 6. Clicking ul:user unlinks staff as well.
    assert (
        process_update(
            factory, platform="telegram", raw_update=cb_update(6, tg_uid, "ul:user"), client=client
        )
        == UpdateResult.PROCESSED
    )
    with factory() as session:
        dual = get_platform_user_links(session, platform="telegram", platform_user_id=tg_uid)
        assert dual.guest_link is None and dual.user_link is None

    # 7. Reusing consumed token shows Persian error.
    assert (
        process_update(
            factory,
            platform="telegram",
            raw_update=msg_update(7, tg_uid, f"/start {guest_token.token}"),
            client=client,
        )
        == UpdateResult.PROCESSED
    )
    assert "نامعتبر" in client.messages[-1]["text"]


def test_router_bale_short_code_flow_and_rate_limit(management_environment):  # noqa: F811
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        guest = Guest(first_name="مهمان", last_name="بله", phone="09120001702")
        session.add(guest)
        session.flush()
        session.add(Wallet(guest_id=guest.id, balance=0))
        guest_id = guest.id

    with factory() as session:
        bale_code = issue_guest_link_token(
            session,
            platform="bale",
            guest_id=guest_id,
            issued_by_type="guest",
            issued_by_id=guest_id,
            short_code=True,
        )

    client = SpyPlatformClient("bale")
    bale_uid = 17201

    assert (
        process_update(
            factory, platform="bale", raw_update=cb_update(1, bale_uid, "lk:menu"), client=client
        )
        == UpdateResult.PROCESSED
    )
    assert {"lk:code", "lk:contact"} <= inline_callbacks(client.messages[-1])

    assert (
        process_update(
            factory, platform="bale", raw_update=cb_update(2, bale_uid, "lk:code"), client=client
        )
        == UpdateResult.PROCESSED
    )

    # 5 wrong attempts fill the 15-minute window.
    for i in range(5):
        assert (
            process_update(
                factory,
                platform="bale",
                raw_update=msg_update(10 + i, bale_uid, f"WRONG00{i}"),
                client=client,
            )
            == UpdateResult.PROCESSED
        )
        assert "نامعتبر" in client.messages[-1]["text"]

    # Cancel resets FSM state without clearing the 5 failed attempts.
    assert (
        process_update(
            factory, platform="bale", raw_update=cb_update(20, bale_uid, "fl:cancel"), client=client
        )
        == UpdateResult.PROCESSED
    )
    assert (
        process_update(
            factory, platform="bale", raw_update=cb_update(21, bale_uid, "lk:code"), client=client
        )
        == UpdateResult.PROCESSED
    )
    assert (
        process_update(
            factory,
            platform="bale",
            raw_update=msg_update(22, bale_uid, bale_code.token),
            client=client,
        )
        == UpdateResult.PROCESSED
    )
    assert "۱۵ دقیقه" in client.messages[-1]["text"]

    # Expire the 15m window -> valid code (lowercase) succeeds and links Bale account!
    with factory() as session, session.begin():
        conv = session.scalar(
            select(BotConversation).where(
                BotConversation.platform == "bale", BotConversation.chat_id == bale_uid
            )
        )
        conv.link_code_window_started_at = datetime.now(UTC) - timedelta(minutes=16)

    assert (
        process_update(
            factory, platform="bale", raw_update=cb_update(23, bale_uid, "lk:code"), client=client
        )
        == UpdateResult.PROCESSED
    )
    assert (
        process_update(
            factory,
            platform="bale",
            raw_update=msg_update(24, bale_uid, bale_code.token.lower()),
            client=client,
        )
        == UpdateResult.PROCESSED
    )
    assert "وصل شد" in client.messages[-1]["text"]
    with factory() as session:
        dual = get_platform_user_links(session, platform="bale", platform_user_id=bale_uid)
        assert dual.guest_link is not None and dual.guest_link.guest_id == guest_id


def test_router_share_contact_forwarded_rejected_and_new_guest_confirmation_flow(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    client = SpyPlatformClient("bale")
    bale_uid = 17301

    # 1. Start Share Contact and send forwarded contact (different user_id) -> rejected.
    process_update(
        factory, platform="bale", raw_update=cb_update(1, bale_uid, "lk:contact"), client=client
    )
    assert client.messages[-1]["reply_markup"]["keyboard"][0][0]["request_contact"] is True
    process_update(
        factory,
        platform="bale",
        raw_update=contact_update(2, bale_uid, 999999, "+98 912 000 1731"),
        client=client,
    )
    assert any("متعلق به همین اکانت نیست" in m["text"] for m in client.messages[-2:])

    # 2. Share own unknown phone -> asks confirmation without auto-creating Guest!
    process_update(
        factory, platform="bale", raw_update=cb_update(3, bale_uid, "lk:contact"), client=client
    )
    process_update(
        factory,
        platform="bale",
        raw_update=contact_update(4, bale_uid, bale_uid, "989120001731"),
        client=client,
    )
    assert client.messages[-2]["reply_markup"] == {"remove_keyboard": True}
    assert "این شماره رو توی سایت هشتی پیدا نکردیم" in client.messages[-1]["text"]
    assert "شمارهٔ شبکهٔ اجتماعیت فرق داره" in client.messages[-1]["text"]
    button_texts = {
        button["text"]
        for row in client.messages[-1]["reply_markup"]["inline_keyboard"]
        for button in row
    }
    assert {"🌱 بار اولمه", "🔁 شماره‌هام فرق داره"} <= button_texts
    assert "ev:list" not in inline_callbacks(client.messages[-1])
    with factory() as session:
        assert session.scalar(select(Guest).where(Guest.phone == "09120001731")) is None
        conv = session.scalar(
            select(BotConversation).where(
                BotConversation.platform == "bale", BotConversation.chat_id == bale_uid
            )
        )
        assert conv.state == BotState.LINK_CONFIRM_NEW_GUEST
        nonce = conv.flow_nonce

    # 3. Stale/wrong nonce is rejected without changing FSM state.
    process_update(
        factory,
        platform="bale",
        raw_update=cb_update(5, bale_uid, "lk:new:wrong000"),
        client=client,
    )
    assert "دیگه فعال نیست" in (client.callbacks[-1]["text"] or "")
    with factory() as session:
        conv = session.scalar(
            select(BotConversation).where(
                BotConversation.platform == "bale", BotConversation.chat_id == bale_uid
            )
        )
        assert conv.state == BotState.LINK_CONFIRM_NEW_GUEST

    # 4. Clicking "قبلاً با شماره دیگری ثبت‌نام کرده‌ام" guides to code/web without creating Guest.
    process_update(
        factory,
        platform="bale",
        raw_update=cb_update(6, bale_uid, f"lk:diff:{nonce}"),
        client=client,
    )
    assert "کد اتصال" in client.messages[-1]["text"]
    with factory() as session:
        assert session.scalar(select(Guest).where(Guest.phone == "09120001731")) is None

    # 5. Repeat Share Contact and confirm "اولین بار است" -> enter name -> atomic create.
    process_update(
        factory, platform="bale", raw_update=cb_update(7, bale_uid, "lk:contact"), client=client
    )
    process_update(
        factory,
        platform="bale",
        raw_update=contact_update(8, bale_uid, bale_uid, "989120001731"),
        client=client,
    )
    with factory() as session:
        nonce2 = session.scalar(
            select(BotConversation.flow_nonce).where(
                BotConversation.platform == "bale", BotConversation.chat_id == bale_uid
            )
        )
    process_update(
        factory,
        platform="bale",
        raw_update=cb_update(9, bale_uid, f"lk:new:{nonce2}"),
        client=client,
    )
    process_update(
        factory, platform="bale", raw_update=msg_update(10, bale_uid, "نیلوفر"), client=client
    )
    process_update(
        factory, platform="bale", raw_update=msg_update(11, bale_uid, "کریمی"), client=client
    )
    assert client.messages[-1]["text"] == (
        "پروفایلت ساخته شد! 🎉\n\n"
        "به ربات هشتی خوش اومدی 👋\n"
        "اینجا می‌تونی هشتی‌های آینده رو ببینی و برای خودت و دوستات ثبت‌نام کنی. 🎟️\n\n"
        "از دکمه‌های پایین شروع کن 👇"
    )
    with factory() as session:
        guest = session.scalar(select(Guest).where(Guest.phone == "09120001731"))
        assert guest is not None and guest.first_name == "نیلوفر" and guest.last_name == "کریمی"
        wallet = session.scalar(select(Wallet).where(Wallet.guest_id == guest.id))
        assert wallet is not None and wallet.balance == 0
        link = session.scalar(
            select(BotLink).where(BotLink.guest_id == guest.id, BotLink.revoked_at.is_(None))
        )
        assert link is not None and link.linked_via == "share_contact"


def test_new_guest_flow_cancel_and_expiry_leave_no_profile(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    client = SpyPlatformClient("telegram")
    user_id = 17302
    phone = "09120001732"

    process_update(
        factory,
        platform="telegram",
        raw_update=cb_update(1, user_id, "lk:contact"),
        client=client,
    )
    process_update(
        factory,
        platform="telegram",
        raw_update=contact_update(2, user_id, user_id, phone),
        client=client,
    )
    with factory() as session:
        nonce = session.scalar(
            select(BotConversation.flow_nonce).where(
                BotConversation.platform == "telegram",
                BotConversation.chat_id == user_id,
            )
        )
    process_update(
        factory,
        platform="telegram",
        raw_update=cb_update(3, user_id, f"lk:new:{nonce}"),
        client=client,
    )
    process_update(
        factory,
        platform="telegram",
        raw_update=msg_update(4, user_id, "/cancel"),
        client=client,
    )
    with factory() as session:
        conversation = session.scalar(
            select(BotConversation).where(
                BotConversation.platform == "telegram",
                BotConversation.chat_id == user_id,
            )
        )
        assert conversation is not None and conversation.state == BotState.LINK_AWAIT_CONTACT
        assert session.scalar(select(Guest).where(Guest.phone == phone)) is None

    process_update(
        factory,
        platform="telegram",
        raw_update=cb_update(5, user_id, "lk:contact"),
        client=client,
    )
    process_update(
        factory,
        platform="telegram",
        raw_update=contact_update(6, user_id, user_id, phone),
        client=client,
    )
    with factory() as session, session.begin():
        conversation = session.scalar(
            select(BotConversation).where(
                BotConversation.platform == "telegram",
                BotConversation.chat_id == user_id,
            )
        )
        assert conversation is not None
        nonce = conversation.flow_nonce
    process_update(
        factory,
        platform="telegram",
        raw_update=cb_update(7, user_id, f"lk:new:{nonce}"),
        client=client,
    )
    with factory() as session, session.begin():
        conversation = session.scalar(
            select(BotConversation).where(
                BotConversation.platform == "telegram",
                BotConversation.chat_id == user_id,
            )
        )
        assert conversation is not None
        conversation.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    process_update(
        factory,
        platform="telegram",
        raw_update=msg_update(8, user_id, "نام آزمایشی"),
        client=client,
    )
    assert any(ERROR_MESSAGES["flow_expired"] in item["text"] for item in client.messages[-2:])
    with factory() as session:
        assert session.scalar(select(Guest).where(Guest.phone == phone)) is None
