"""Handlers for /start, deep-link/code linking, Share Contact, dual-role status, and /unlink."""

from sqlalchemy.orm import Session, sessionmaker

from app.bot import Platform
from app.bot.clients.bale import BALE_CAPABILITIES
from app.bot.clients.base import BotPlatformClient, NormalizedUpdate
from app.bot.fsm import BotState, locked_conversation
from app.bot.handlers.common import answer_callback_safely, live_role_flags, send_home_menu
from app.bot.keyboards import (
    BTN_EVENTS,
    BTN_HELP,
    BTN_RESTART,
    LEGACY_BTN_EVENTS,
    cancel_only_keyboard,
    different_phone_link_keyboard,
    help_keyboard,
    link_method_keyboard,
    new_guest_confirm_keyboard,
    persistent_nav_keyboard,
    remove_reply_keyboard,
    share_contact_reply_keyboard,
    unlink_menu_keyboard,
)
from app.bot.messages import ERROR_MESSAGES, format_help_message
from app.services.bot_links import (
    BotLinkError,
    LinkResult,
    consume_link_code,
    consume_link_token,
    create_and_link_new_guest,
    link_guest_by_share_contact,
    unlink_by_platform_user,
)
from app.services.public import get_public_settings


def _format_link_success(result: LinkResult) -> str:
    assert result.link is not None
    role_text = "حساب دبیر/مدیر هشتی" if result.link.actor_type == "user" else "حساب هشتی‌نشینی"
    if result.status == "already_linked":
        return f"✅ {role_text} از قبل به این ربات وصله."
    if result.status == "replaced":
        return f"✅ {role_text} جایگزین شد و حالا به این ربات وصله."
    return f"✅ {role_text} به این ربات وصل شد."


def _show_unlink_menu(
    session_factory: sessionmaker[Session],
    client: BotPlatformClient,
    *,
    platform: Platform,
    chat_id: int,
    user_id: int,
) -> None:
    is_guest, is_staff, guest_label, staff_label = live_role_flags(
        session_factory, platform=platform, platform_user_id=user_id
    )
    if not is_guest and not is_staff:
        send_home_menu(
            session_factory,
            client,
            platform=platform,
            chat_id=chat_id,
            user_id=user_id,
            prefix="فعلاً هیچ حسابی به این ربات وصل نیست.",
        )
        return
    lines = ["🔗 حساب‌های متصل به این ربات:"]
    if is_guest and guest_label:
        lines.append(f"• حساب هشتی‌نشینی: {guest_label}")
    if is_staff and staff_label:
        lines.append(f"• حساب دبیر/مدیر: {staff_label}")
    lines.append("برای قطع هر کدوم، دکمه‌اش رو بزن 👇")
    client.send_message(
        chat_id,
        "\n".join(lines),
        reply_markup=unlink_menu_keyboard(has_guest_link=is_guest, has_user_link=is_staff),
    )


def _show_link_menu(client: BotPlatformClient, *, platform: Platform, chat_id: int) -> None:
    if platform == "bale" and not BALE_CAPABILITIES.supports_deep_link:
        text = (
            "🔗 اتصال ربات به سایت هشتی\n\n"
            "شمارهٔ بله‌ات با شماره‌ای که توی سایت هشتی ثبت کردی یکیه؟ 📱\n"
            "فقط «ارسال شماره تماس من» رو بزن تا حسابت وصل بشه. اگه هنوز حساب نداری، "
            "بعد از ارسال شماره می‌تونی بسازیش.\n\n"
            "شماره‌ها فرق دارن؟ نگران نباش 😊 برو توی پروفایلت در سایت هشتی، "
            "از بخش «اتصال به ربات» کد اتصال ۸ کاراکتری بگیر و گزینهٔ «ورود کد اتصال یک‌بارمصرف» "
            "رو بزن. 🔐\n\n"
            "این راه رو گذاشتیم چون ممکنه شمارهٔ سایتت با شمارهٔ شبکه‌های اجتماعی‌ات یکی نباشه. 🌱"
        )
    else:
        text = (
            "🔗 اتصال ربات به سایت هشتی\n\n"
            "شمارهٔ تلگرامت با شماره‌ای که توی سایت هشتی ثبت کردی یکیه؟ 📱\n"
            "فقط «ارسال شماره تماس من» رو بزن تا حسابت وصل بشه. اگه هنوز حساب نداری، "
            "بعد از ارسال شماره می‌تونی بسازیش.\n\n"
            "شماره‌ها فرق دارن؟ نگران نباش 😊 برو توی پروفایلت در سایت هشتی، "
            "از بخش «اتصال به ربات» لینک یک‌بارمصرف بگیر و بازش کن. 🔐\n\n"
            "این راه رو گذاشتیم چون ممکنه شمارهٔ سایتت با شمارهٔ شبکه‌های اجتماعی‌ات یکی نباشه. 🌱"
        )
    client.send_message(chat_id, text, reply_markup=link_method_keyboard(platform=platform))


def _send_help(
    session_factory: sessionmaker[Session],
    client: BotPlatformClient,
    *,
    platform: Platform,
    chat_id: int,
) -> None:
    with session_factory() as session:
        settings = get_public_settings(session)
    support_link = (
        settings.get("bale_support_link")
        if platform == "bale"
        else settings.get("telegram_support_link")
    )
    text = format_help_message(
        platform=platform,
        support_link=support_link,
        support_phone=settings.get("support_phone"),
    )
    client.send_message(chat_id, text, reply_markup=help_keyboard())


def _handle_callback(
    session_factory: sessionmaker[Session],
    update: NormalizedUpdate,
    client: BotPlatformClient,
) -> bool:
    data = update.callback_data or ""
    if update.chat_id is None or update.from_user_id is None:
        return False
    chat_id = update.chat_id
    user_id = update.from_user_id
    platform = update.platform

    if data == "mn:home":
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle()
        answer_callback_safely(client, update.callback_query_id)
        send_home_menu(
            session_factory, client, platform=platform, chat_id=chat_id, user_id=user_id
        )
        return True

    if data == "hl:show":
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle(preserve_payment_return=True)
        answer_callback_safely(client, update.callback_query_id)
        is_guest, _, _, _ = live_role_flags(
            session_factory, platform=platform, platform_user_id=user_id
        )
        if is_guest:
            _send_help(session_factory, client, platform=platform, chat_id=chat_id)
        else:
            send_home_menu(
                session_factory, client, platform=platform, chat_id=chat_id, user_id=user_id
            )
        return True

    if data == "fl:cancel":
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle()
        answer_callback_safely(client, update.callback_query_id, "لغو شد")
        client.send_message(chat_id, "فرایند لغو شد.", reply_markup=persistent_nav_keyboard())
        send_home_menu(
            session_factory, client, platform=platform, chat_id=chat_id, user_id=user_id
        )
        return True

    if data == "lk:menu":
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle(preserve_payment_return=True)
        answer_callback_safely(client, update.callback_query_id)
        _show_link_menu(client, platform=platform, chat_id=chat_id)
        return True

    if data == "lk:web_help":
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle(preserve_payment_return=True)
        answer_callback_safely(client, update.callback_query_id)
        platform_name = "بله" if platform == "bale" else "تلگرام"
        your_platform = "بله‌ات" if platform == "bale" else "تلگرامت"
        client.send_message(
            chat_id,
            "🌐 اتصال از طریق سایت هشتی\n\n"
            "برو توی حسابت در سایت هشتی:\n"
            "👤 هشتی‌نشین: صفحهٔ «حساب من» (/account)\n"
            "🛠 دبیر یا مدیر هشتی: پنل مدیریت (/panel)\n\n"
            f"از بخش «اتصال به ربات»، لینک یک‌بارمصرف {platform_name} رو بگیر و بازش کن؛ "
            "لازم نیست چیزی اینجا تایپ کنی. همین که لینک رو باز کنی، حسابت وصل می‌شه. 🔗\n\n"
            f"این روش مخصوص وقتیه که شمارهٔ {your_platform} با شمارهٔ ثبت‌شده توی سایت فرق داره. "
            "اگه به حسابت دسترسی نداری، از دبیر یا مدیر هشتی لینک اتصال بگیر. 🔐",
        )
        send_home_menu(
            session_factory, client, platform=platform, chat_id=chat_id, user_id=user_id
        )
        return True

    if data == "lk:contact":
        if platform == "bale" and not BALE_CAPABILITIES.supports_share_contact_owner:
            answer_callback_safely(client, update.callback_query_id)
            client.send_message(
                chat_id,
                "اتصال با ارسال شماره فعلاً اینجا فعال نیست. "
                "از کد اتصال سایت یا دبیر/مدیر استفاده کن. 🔑",
            )
            return True
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.set_state(BotState.LINK_AWAIT_CONTACT, {})
        answer_callback_safely(client, update.callback_query_id)
        client.send_message(
            chat_id,
            "شماره‌ات با شمارهٔ سایت یکیه؟ دکمهٔ «📱 ارسال شماره تماس من» رو بزن 👇",
            reply_markup=share_contact_reply_keyboard(),
        )
        return True

    if data == "lk:code":
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.set_state(BotState.LINK_AWAIT_CODE, {})
        answer_callback_safely(client, update.callback_query_id)
        client.send_message(
            chat_id,
            "کد اتصال ۸ کاراکتری رو که از سایت هشتی یا دبیر/مدیر گرفتی اینجا بنویس 👇",
            reply_markup=cancel_only_keyboard(),
        )
        return True

    if data.startswith("lk:new:") or data.startswith("lk:diff:"):
        action, nonce = data.split(":")[1], data.split(":", 2)[2]
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if h.state != BotState.LINK_CONFIRM_NEW_GUEST or not h.verify_nonce(nonce):
                answer_callback_safely(
                    client, update.callback_query_id, ERROR_MESSAGES["stale_button"]
                )
                return True
            if action == "new":
                phone = h.payload.get("phone")
                h.set_state(BotState.LINK_NEW_GUEST_FIRST_NAME, {"phone": phone})
                next_action = "ask_first_name"
            else:
                h.reset_to_idle(preserve_payment_return=True)
                next_action = "show_diff_phone"
        answer_callback_safely(client, update.callback_query_id)
        if next_action == "ask_first_name":
            client.send_message(
                chat_id,
                "اسمت چیه؟ <b>فقط نام کوچک</b> رو بنویس 👇",
                reply_markup=cancel_only_keyboard(),
                parse_mode="HTML",
            )
        else:
            if platform == "bale" and not BALE_CAPABILITIES.supports_deep_link:
                help_msg = (
                    "برای وصل شدن به حساب قبلیت، کد اتصال ۸ کاراکتری رو از صفحهٔ «حساب من» "
                    "توی سایت هشتی (/account) یا از دبیر/مدیر بگیر و گزینهٔ «ورود کد اتصال "
                    "یک‌بارمصرف» رو بزن. 🔑"
                )
            else:
                help_msg = (
                    "برای وصل شدن به حساب قبلیت، لینک اتصال یک‌بارمصرف رو از صفحهٔ «حساب من» "
                    "توی سایت هشتی (/account) یا از دبیر/مدیر بگیر و بازش کن. 🔗"
                )
            client.send_message(
                chat_id,
                help_msg,
                reply_markup=different_phone_link_keyboard(platform=platform),
            )
        return True

    if data == "ul:menu":
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle(preserve_payment_return=True)
        answer_callback_safely(client, update.callback_query_id)
        _show_unlink_menu(
            session_factory, client, platform=platform, chat_id=chat_id, user_id=user_id
        )
        return True

    if data in {"ul:guest", "ul:user"}:
        target_role = "guest" if data == "ul:guest" else "user"
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle(preserve_payment_return=True)
        try:
            with session_factory() as session:
                unlink_by_platform_user(
                    session,
                    platform=platform,
                    platform_user_id=user_id,
                    actor_type=target_role,  # type: ignore[arg-type]
                )
            label = "حساب هشتی‌نشینی" if target_role == "guest" else "حساب دبیر/مدیر هشتی"
            msg = f"✅ اتصال {label} قطع شد."
        except BotLinkError:
            msg = "اتصال فعالی برای این نقش پیدا نشد."
        answer_callback_safely(client, update.callback_query_id)
        send_home_menu(
            session_factory,
            client,
            platform=platform,
            chat_id=chat_id,
            user_id=user_id,
            prefix=msg,
        )
        return True

    return False


def _handle_message(
    session_factory: sessionmaker[Session],
    update: NormalizedUpdate,
    client: BotPlatformClient,
) -> bool:
    if update.chat_id is None or update.from_user_id is None:
        return False
    chat_id = update.chat_id
    user_id = update.from_user_id
    platform = update.platform
    text = (update.text or "").strip()

    # Global commands override active FSM states (while preserving rate-limit counters!).
    if text == "/cancel" or text == "❌ انصراف":
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle()
        client.send_message(chat_id, "فرایند لغو شد.", reply_markup=persistent_nav_keyboard())
        send_home_menu(
            session_factory, client, platform=platform, chat_id=chat_id, user_id=user_id
        )
        return True

    if text in {"/help", BTN_HELP}:
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle(preserve_payment_return=True)
        is_guest, _, _, _ = live_role_flags(
            session_factory, platform=platform, platform_user_id=user_id
        )
        if is_guest:
            _send_help(session_factory, client, platform=platform, chat_id=chat_id)
        else:
            send_home_menu(
                session_factory, client, platform=platform, chat_id=chat_id, user_id=user_id
            )
        return True

    if text in {BTN_EVENTS, LEGACY_BTN_EVENTS}:
        return False

    if text == "/start" or text.startswith("/start ") or text == BTN_RESTART:
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle(preserve_payment_return=text.startswith("/start "))
        parts = text.split(maxsplit=1) if text.startswith("/start ") else []
        if len(parts) == 2 and parts[1].strip():
            raw_token = parts[1].strip()
            try:
                with session_factory() as session:
                    result = consume_link_token(
                        session,
                        platform=platform,
                        raw_token=raw_token,
                        platform_user_id=user_id,
                        platform_chat_id=chat_id,
                    )
                prefix = _format_link_success(result)
            except BotLinkError as error:
                prefix = ERROR_MESSAGES.get(error.code, ERROR_MESSAGES["token_invalid"])
            send_home_menu(
                session_factory,
                client,
                platform=platform,
                chat_id=chat_id,
                user_id=user_id,
                prefix=prefix,
                with_welcome_photo=True,
            )
            return True
        send_home_menu(
            session_factory,
            client,
            platform=platform,
            chat_id=chat_id,
            user_id=user_id,
            with_welcome_photo=True,
        )
        return True

    if text == "/unlink":
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle()
        _show_unlink_menu(
            session_factory, client, platform=platform, chat_id=chat_id, user_id=user_id
        )
        return True

    if text == "/link":
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle(preserve_payment_return=True)
        _show_link_menu(client, platform=platform, chat_id=chat_id)
        return True

    if text.startswith("/"):
        return False

    # Inspect current FSM state for link-related flows (and notify on expired flows).
    with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
        state = h.state
        payload = h.payload
        was_expired = h.was_expired

    if was_expired:
        is_guest, _, _, _ = live_role_flags(
            session_factory, platform=platform, platform_user_id=user_id
        )
        client.send_message(
            chat_id,
            ERROR_MESSAGES["flow_expired"],
            reply_markup=persistent_nav_keyboard() if is_guest else remove_reply_keyboard(),
        )
        send_home_menu(
            session_factory, client, platform=platform, chat_id=chat_id, user_id=user_id
        )
        return True

    if state == BotState.LINK_AWAIT_CODE:
        if not text:
            client.send_message(
                chat_id,
                "لطفاً کد اتصال ۸ کاراکتری رو به‌صورت متن بنویس و بفرست 👇",
                reply_markup=cancel_only_keyboard(),
            )
            return True
        try:
            with session_factory() as session:
                result = consume_link_code(
                    session,
                    platform=platform,
                    raw_code=text,
                    platform_user_id=user_id,
                    platform_chat_id=chat_id,
                )
        except BotLinkError as error:
            if error.code == "token_invalid":
                client.send_message(
                    chat_id,
                    ERROR_MESSAGES["token_invalid"],
                    reply_markup=cancel_only_keyboard(),
                )
                return True
            with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
                h.reset_to_idle(preserve_payment_return=True)
            send_home_menu(
                session_factory,
                client,
                platform=platform,
                chat_id=chat_id,
                user_id=user_id,
                prefix=ERROR_MESSAGES.get(error.code, ERROR_MESSAGES["token_invalid"]),
            )
            return True

        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle(preserve_payment_return=True)
        send_home_menu(
            session_factory,
            client,
            platform=platform,
            chat_id=chat_id,
            user_id=user_id,
            prefix=_format_link_success(result),
        )
        return True

    if state == BotState.LINK_AWAIT_CONTACT:
        if update.contact is None:
            client.send_message(
                chat_id,
                "برای ارسال شماره، دکمهٔ «📱 ارسال شماره تماس من» رو بزن یا انصراف بده 👇",
                reply_markup=share_contact_reply_keyboard(),
            )
            return True
        try:
            with session_factory() as session:
                result = link_guest_by_share_contact(
                    session,
                    platform=platform,
                    platform_user_id=user_id,
                    platform_chat_id=chat_id,
                    contact_user_id=update.contact.user_id,
                    contact_phone=update.contact.phone_number,
                )
        except BotLinkError as error:
            with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
                h.reset_to_idle(preserve_payment_return=True)
            is_guest, _, _, _ = live_role_flags(
                session_factory, platform=platform, platform_user_id=user_id
            )
            client.send_message(
                chat_id,
                ERROR_MESSAGES.get(error.code, ERROR_MESSAGES["temporary_error"]),
                reply_markup=persistent_nav_keyboard() if is_guest else remove_reply_keyboard(),
            )
            send_home_menu(
                session_factory, client, platform=platform, chat_id=chat_id, user_id=user_id
            )
            return True

        if result.status == "guest_not_found":
            with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
                nonce = h.set_state(
                    BotState.LINK_CONFIRM_NEW_GUEST,
                    {"phone": result.phone},
                    generate_nonce=True,
                )
            assert nonce is not None
            client.send_message(
                chat_id,
                "شماره‌ات دریافت شد ✅",
                reply_markup=remove_reply_keyboard(),
            )
            client.send_message(
                chat_id,
                "🔎 این شماره رو توی سایت هشتی پیدا نکردیم.\n\n"
                "برای اینکه درست راهنماییت کنیم، بگو:\n"
                "🌱 بار اوله میای؟\n"
                "🔁 یا شماره‌ای که توی سایت ثبت کردی با شمارهٔ شبکهٔ اجتماعیت فرق داره؟",
                reply_markup=new_guest_confirm_keyboard(nonce),
            )
            return True

        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle(preserve_payment_return=True)
        client.send_message(chat_id, "شماره‌ات تأیید شد ✅", reply_markup=persistent_nav_keyboard())
        send_home_menu(
            session_factory,
            client,
            platform=platform,
            chat_id=chat_id,
            user_id=user_id,
            prefix=_format_link_success(result),
        )
        return True

    if state == BotState.LINK_NEW_GUEST_FIRST_NAME:
        if not text or len(text) > 100:
            client.send_message(
                chat_id,
                ERROR_MESSAGES["invalid_registration"],
                reply_markup=cancel_only_keyboard(),
            )
            return True
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.set_state(
                BotState.LINK_NEW_GUEST_LAST_NAME,
                {"phone": payload.get("phone"), "first_name": text},
            )
        client.send_message(
            chat_id,
            "حالا <b>نام خانوادگی</b> رو هم بنویس 👇",
            reply_markup=cancel_only_keyboard(),
            parse_mode="HTML",
        )
        return True

    if state == BotState.LINK_NEW_GUEST_LAST_NAME:
        if not text or len(text) > 100:
            client.send_message(
                chat_id,
                ERROR_MESSAGES["invalid_registration"],
                reply_markup=cancel_only_keyboard(),
            )
            return True
        phone = str(payload.get("phone") or "")
        first_name = str(payload.get("first_name") or "")
        include_welcome = True
        try:
            with session_factory() as session:
                result = create_and_link_new_guest(
                    session,
                    platform=platform,
                    platform_user_id=user_id,
                    platform_chat_id=chat_id,
                    phone=phone,
                    first_name=first_name,
                    last_name=text,
                )
            if result.created_guest:
                include_welcome = False
                prefix = (
                    "پروفایلت ساخته شد! 🎉\n\n"
                    "به ربات هشتی خوش اومدی 👋\n"
                    "اینجا می‌تونی هشتی‌های آینده رو ببینی و برای خودت و دوستات "
                    "ثبت‌نام کنی. 🎟️\n\n"
                    "از دکمه‌های پایین شروع کن 👇"
                )
            else:
                prefix = f"حسابت پیدا شد ✅\n{_format_link_success(result)}"
        except BotLinkError as error:
            prefix = ERROR_MESSAGES.get(error.code, ERROR_MESSAGES["temporary_error"])
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle(preserve_payment_return=True)
        send_home_menu(
            session_factory,
            client,
            platform=platform,
            chat_id=chat_id,
            user_id=user_id,
            prefix=prefix,
            include_welcome=include_welcome,
        )
        return True

    return False


def handle_start_link_update(
    session_factory: sessionmaker[Session],
    update: NormalizedUpdate,
    client: BotPlatformClient,
) -> bool:
    """Return True if the update was handled by Start/Link/Unlink flows."""
    if update.kind == "callback_query":
        return _handle_callback(session_factory, update, client)
    if update.kind == "message":
        return _handle_message(session_factory, update, client)
    return False
