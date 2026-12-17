"""Inline and reply keyboard builders shared across Telegram and Bale."""

from app.bot import Platform
from app.bot.clients.bale import BALE_CAPABILITIES
from app.bot.messages import format_event_label, format_toman, persian_digits, truncate_text

BTN_RESTART = "🔄 شروع مجدد"
BTN_EVENTS = "📅 هشتی‌های آینده"
LEGACY_BTN_EVENTS = "📅 رویدادهای باز"
BTN_HELP = "❓ راهنما"

MAX_SINGLE_BUTTON_TITLE = 28
MAX_MEMBER_BUTTON_NAME = 18


def persistent_nav_keyboard() -> dict:
    """Compact persistent bottom reply keyboard for quick restart, events, and help."""
    return {
        "keyboard": [
            [{"text": BTN_RESTART}, {"text": BTN_EVENTS}, {"text": BTN_HELP}],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }


def main_menu_keyboard(*, is_guest_linked: bool, is_staff_linked: bool) -> dict:
    rows: list[list[dict]] = [
        [{"text": BTN_EVENTS, "callback_data": "ev:list"}],
    ]
    if is_guest_linked:
        rows.append(
            [
                {"text": "💳 شارژ کیف پول", "callback_data": "py:topup"},
                {"text": "👛 پرداخت هشتی‌ها", "callback_data": "wl:menu"},
            ]
        )
    else:
        rows.append([{"text": "🔗 اتصال حساب", "callback_data": "lk:menu"}])

    bottom_row: list[dict] = []
    if is_guest_linked or is_staff_linked:
        bottom_row.append({"text": "🔌 مدیریت اتصال", "callback_data": "ul:menu"})
    bottom_row.append({"text": "❓ راهنما", "callback_data": "hl:show"})
    rows.append(bottom_row)
    return {"inline_keyboard": rows}


def help_keyboard() -> dict:
    return {
        "inline_keyboard": [
            [{"text": BTN_EVENTS, "callback_data": "ev:list"}],
            [{"text": "🏠 بازگشت به منوی اصلی", "callback_data": "mn:home"}],
        ]
    }


def link_method_keyboard(*, platform: Platform) -> dict:
    rows: list[list[dict]] = []
    if platform == "telegram" or BALE_CAPABILITIES.supports_share_contact_owner:
        rows.append([{"text": "📱 ارسال شماره تماس من", "callback_data": "lk:contact"}])
    if platform == "bale" and not BALE_CAPABILITIES.supports_deep_link:
        rows.append([{"text": "🔑 ورود کد اتصال یک‌بارمصرف", "callback_data": "lk:code"}])
    else:
        rows.append([{"text": "🌐 اتصال از طریق لینک وب", "callback_data": "lk:web_help"}])
    rows.append([{"text": "❌ انصراف", "callback_data": "fl:cancel"}])
    return {"inline_keyboard": rows}


def share_contact_reply_keyboard(button_text: str = "📱 ارسال شماره تماس من") -> dict:
    return {
        "keyboard": [
            [{"text": button_text, "request_contact": True}],
            [{"text": "❌ انصراف"}],
        ],
        "resize_keyboard": True,
        "one_time_keyboard": True,
    }


def remove_reply_keyboard() -> dict:
    return {"remove_keyboard": True}


def new_guest_confirm_keyboard(nonce: str) -> dict:
    return {
        "inline_keyboard": [
            [{"text": "🌱 بار اولمه", "callback_data": f"lk:new:{nonce}"}],
            [{"text": "🔁 شماره‌هام فرق داره", "callback_data": f"lk:diff:{nonce}"}],
            [{"text": "❌ انصراف", "callback_data": "fl:cancel"}],
        ]
    }


def different_phone_link_keyboard(*, platform: Platform) -> dict:
    rows: list[list[dict]] = []
    if platform == "bale" and not BALE_CAPABILITIES.supports_deep_link:
        rows.append([{"text": "🔑 ورود کد اتصال", "callback_data": "lk:code"}])
    else:
        rows.append([{"text": "🌐 گرفتن لینک از سایت", "callback_data": "lk:web_help"}])
    rows.append([{"text": "❌ انصراف", "callback_data": "fl:cancel"}])
    return {"inline_keyboard": rows}


def unlink_menu_keyboard(*, has_guest_link: bool, has_user_link: bool) -> dict:
    rows: list[list[dict]] = []
    if has_guest_link:
        rows.append([{"text": "🔌 قطع اتصال حساب هشتی‌نشینی", "callback_data": "ul:guest"}])
    if has_user_link:
        rows.append([{"text": "🔌 قطع اتصال حساب دبیر/مدیر", "callback_data": "ul:user"}])
    rows.append([{"text": "🏠 بازگشت به منو", "callback_data": "mn:home"}])
    return {"inline_keyboard": rows}


def _event_button_text(event_number: int, title: str) -> str:
    prefix = format_event_label(event_number)
    short_title = truncate_text(persian_digits(title), MAX_SINGLE_BUTTON_TITLE)
    return f"{prefix} — {short_title}"


def events_list_keyboard(events: list[dict]) -> dict:
    rows = [
        [
            {
                "text": _event_button_text(int(event["event_number"]), str(event["title"])),
                "callback_data": f"ev:show:{event['id']}",
            }
        ]
        for event in events
    ]
    rows.append([{"text": "🏠 بازگشت به منو", "callback_data": "mn:home"}])
    return {"inline_keyboard": rows}


def event_detail_keyboard(event_id: int, *, campaign_id: int | None = None) -> dict:
    single_cb = (
        f"cp:s:{campaign_id}:{event_id}" if campaign_id is not None else f"rg:single:{event_id}"
    )
    group_cb = (
        f"cp:g:{campaign_id}:{event_id}" if campaign_id is not None else f"rg:group:{event_id}"
    )
    return {
        "inline_keyboard": [
            [
                {"text": "👤 فقط خودم", "callback_data": single_cb},
                {"text": "👥 خودم و همراهانم", "callback_data": group_cb},
            ],
            [{"text": "🔙 برگشت به هشتی‌های آینده", "callback_data": "ev:list"}],
        ]
    }


def group_review_keyboard(nonce: str, *, can_add_more: bool, member_count: int) -> dict:
    rows: list[list[dict]] = []
    if can_add_more:
        rows.append([{"text": "➕ افزودن همراه", "callback_data": f"rg:add:{nonce}"}])
    if member_count > 0:
        rows.append([{"text": "✏️ ویرایش یا حذف همراه", "callback_data": f"rg:edit:{nonce}"}])
        rows.append([{"text": "✅ ثبت‌نام نهایی", "callback_data": f"rg:sub:{nonce}"}])
    rows.append([{"text": "❌ انصراف", "callback_data": "fl:cancel"}])
    return {"inline_keyboard": rows}


def group_edit_members_keyboard(members: list[dict], nonce: str) -> dict:
    rows: list[list[dict]] = []
    for index, member in enumerate(members):
        full_name = truncate_text(
            f"{member['first_name']} {member['last_name']}".strip(), MAX_MEMBER_BUTTON_NAME
        )
        rows.append(
            [
                {
                    "text": f"✏️ {persian_digits(index + 1)}. {full_name}",
                    "callback_data": f"rg:edt:{index}:{nonce}",
                },
                {"text": "🗑 حذف", "callback_data": f"rg:del:{index}:{nonce}"},
            ]
        )
    rows.append([{"text": "🔙 بازگشت به خلاصه", "callback_data": f"rg:back:{nonce}"}])
    return {"inline_keyboard": rows}


def payment_events_keyboard(registrations: list[dict]) -> dict:
    rows = [
        [
            {
                "text": _event_button_text(int(reg["event_number"]), str(reg["event_title"])),
                "callback_data": f"py:ev:{reg['event_id']}",
            }
        ]
        for reg in registrations
    ]
    rows.append([{"text": "❌ انصراف", "callback_data": "fl:cancel"}])
    return {"inline_keyboard": rows}


def payment_confirm_keyboard(nonce: str) -> dict:
    return {
        "inline_keyboard": [
            [{"text": "✅ ثبت نهایی رسید", "callback_data": f"py:ok:{nonce}"}],
            [{"text": "❌ انصراف", "callback_data": "fl:cancel"}],
        ]
    }


def payment_review_keyboard(payment_id: int) -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": "✅ تأیید", "callback_data": f"pr:ok:{payment_id}"},
                {"text": "❌ رد", "callback_data": f"pr:no:{payment_id}"},
            ]
        ]
    }


def reject_reason_keyboard(payment_id: int, nonce: str) -> dict:
    return {
        "inline_keyboard": [
            [{"text": "ثبت رد بدون دلیل", "callback_data": f"pr:nr:{payment_id}:{nonce}"}],
            [{"text": "❌ انصراف", "callback_data": "fl:cancel"}],
        ]
    }


def wallet_registrations_keyboard(registrations: list[dict]) -> dict:
    rows = [
        [
            {
                "text": (
                    f"{format_event_label(int(reg['event_number']))}"
                    f" — بدهی: {format_toman(int(reg['debt']))}"
                ),
                "callback_data": f"st:show:{reg['id']}",
            }
        ]
        for reg in registrations
    ]
    rows.append([{"text": "🏠 بازگشت به منو", "callback_data": "mn:home"}])
    return {"inline_keyboard": rows}


def settle_confirm_keyboard(
    registration_id: int, nonce: str, *, payable_amount: int,
    event_id: int | None = None,
) -> dict:
    rows: list[list[dict]] = []
    if payable_amount > 0:
        rows.append(
            [
                {
                    "text": f"✅ تسویه {format_toman(payable_amount)} از کیف پول",
                    "callback_data": f"st:ok:{registration_id}:{nonce}",
                }
            ]
        )
    if event_id is not None:
        rows.append([{
            "text": "🧾 ثبت رسید برای این هشتی", "callback_data": f"py:receipt:{event_id}",
        }])
    rows.append([{"text": "🔙 بازگشت به وضعیت مالی", "callback_data": "wl:menu"}])
    return {"inline_keyboard": rows}


def cancel_only_keyboard() -> dict:
    return {"inline_keyboard": [[{"text": "❌ انصراف", "callback_data": "fl:cancel"}]]}
