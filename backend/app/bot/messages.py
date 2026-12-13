"""Persian message formatting, Jalali date conversion, and user-facing error texts."""

import re
from datetime import date, time
from html import escape

from persiantools.jdatetime import JalaliDate

PERSIAN_DIGITS_MAP = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

JALALI_MONTHS = (
    "",
    "فروردین",
    "اردیبهشت",
    "خرداد",
    "تیر",
    "مرداد",
    "شهریور",
    "مهر",
    "آبان",
    "آذر",
    "دی",
    "بهمن",
    "اسفند",
)

ATTENDANCE_LABELS = {
    "pending": "در انتظار",
    "present": "حاضر",
    "absent_kept": "غایب با حفظ اعتبار",
    "absent_forfeited": "غایب با سوخت اعتبار",
}

REGISTRATION_STATUS_LABELS = {
    "active": "فعال",
    "cancelled": "لغوشده",
}

PAYMENT_STATUS_LABELS = {
    "pending": "در انتظار بررسی",
    "approved": "تأییدشده",
    "rejected": "ردشده",
}

ERROR_MESSAGES = {
    "stale_button": "⏳ این دکمه دیگه فعال نیست. از منوی اصلی دوباره شروع کن.",
    "flow_expired": "⏳ زمان این مرحله تموم شد. نگران نباش، می‌تونی دوباره شروع کنی.",
    "no_open_events": "فعلاً هشتیِ آینده‌ای برای ثبت‌نام نداریم. به‌زودی دوباره سر بزن 📅",
    "event_not_found": "این هشتی پیدا نشد یا دیگه برای ثبت‌نام باز نیست.",
    "registration_closed": "ثبت‌نام این هشتی بسته شده.",
    "event_cancelled": "این هشتی لغو شده.",
    "already_registered": "این شماره قبلاً برای این هشتی ثبت‌نام شده.",
    "registration_cancelled": (
        "این ثبت‌نام قبلاً لغو شده و خودکار فعال نمی‌شه؛ با دبیر هشتی هماهنگ کن."
    ),
    "duplicate_member": "یک شماره در فهرست ثبت‌نام تکرار شده.",
    "too_many_members": "تعداد افراد این ثبت‌نام بیشتر از حد مجازه.",
    "invalid_registration": "نام یا نام خانوادگی درست وارد نشده؛ یک بار دیگه امتحان کن.",
    "invalid_phone": "شماره موبایل درست نیست. لطفاً شماره‌ای مثل ۰۹۱۲۳۴۵۶۷۸۹ بفرست.",
    "contact_owner_mismatch": (
        "این شماره متعلق به همین اکانت نیست. "
        "لطفاً با دکمهٔ «ارسال شماره تماس من» شمارهٔ خودت رو بفرست."
    ),
    "profile_already_linked": (
        "این شماره قبلاً به یه اکانت دیگه وصل شده. برای تغییرش، از صفحهٔ «حساب من» توی سایت "
        "(/account) یا با هماهنگی دبیر/مدیر، لینک یا کد اتصال یک‌بارمصرف بگیر."
    ),
    "platform_account_already_linked": (
        "این اکانت قبلاً به یه حساب دیگه وصل شده. اول از «مدیریت اتصال» اتصال قبلی رو قطع کن."
    ),
    "token_invalid": "این لینک یا کد اتصال نامعتبره، منقضی شده یا قبلاً استفاده شده.",
    "link_code_rate_limited": (
        "تعداد تلاش‌های ناموفق به سقف ۵ بار رسید. لطفاً ۱۵ دقیقهٔ دیگه دوباره امتحان کن ⏳"
    ),
    "account_inactive": "حساب کاربریت غیرفعاله و الان امکان استفاده از ربات وجود نداره.",
    "link_required": "برای این کار اول باید حسابت رو به ربات وصل کنی 🔗",
    "no_active_registration": "برای ثبت رسید، باید ثبت‌نام فعال در یک هشتیِ لغونشده داشته باشی.",
    "invalid_amount": "مبلغ باید یه عدد صحیح و بزرگ‌تر از صفر (به تومان) باشه.",
    "invalid_receipt_size": "حجم فایل رسید نباید بیشتر از ۵ مگابایت باشه.",
    "invalid_receipt_image": (
        "فرمت یا فایل رسید معتبر نیست (فرمت‌های مجاز: JPG، PNG، WebP یا HEIC)."
    ),
    "payment_already_reviewed": "این رسید قبلاً بررسی شده.",
    "insufficient_balance": "موجودی کیف پولت برای تسویه کافی نیست.",
    "zero_debt": "این هشتی دیگه بدهیِ تسویه‌نشده نداره ✅",
    "temporary_error": (
        "یه خطای موقت تو ارتباط با سرور پیش اومد. لطفاً چند لحظهٔ دیگه دوباره امتحان کن."
    ),
}


def persian_digits(value: str | int) -> str:
    return str(value).translate(PERSIAN_DIGITS_MAP)


def format_event_label(event_number: int) -> str:
    return f"هشتی {persian_digits(event_number)}"


def truncate_text(text: str, max_len: int) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) <= max_len:
        return cleaned
    if max_len <= 1:
        return "…"
    cut = cleaned[: max_len - 1].rstrip()
    if " " in cut and len(cut) > max_len // 2:
        cut = cut.rsplit(" ", 1)[0].rstrip(" ،؛.:-—")
    return f"{cut}…"


def format_toman(amount: int) -> str:
    formatted = f"{amount:,}".replace(",", "٬")
    return f"{persian_digits(formatted)} تومان"


def format_jalali_date(value: date | None) -> str:
    if value is None:
        return "اعلام بعدی"
    jdate = JalaliDate.to_jalali(value.year, value.month, value.day)
    month_name = JALALI_MONTHS[jdate.month]
    return f"{persian_digits(jdate.day)} {month_name} {persian_digits(jdate.year)}"


def format_event_time(
    *,
    time_mode: str,
    event_date: date | None,
    start_time: time | None,
    time_text: str | None,
) -> str:
    if time_mode == "exact":
        date_part = format_jalali_date(event_date)
        if start_time is not None:
            return f"{date_part} — ساعت {persian_digits(start_time.strftime('%H:%M'))}"
        return date_part
    if time_mode == "approximate" and time_text:
        return persian_digits(time_text)
    return "اعلام بعدی"


def format_event_location(
    *,
    location_mode: str,
    location_title: str | None = None,
    location_address: str | None = None,
    location_text: str | None = None,
) -> str:
    if location_mode == "exact":
        parts = [part for part in (location_title, location_address) if part]
        return " — ".join(parts) if parts else "اعلام بعدی"
    if location_mode == "approximate" and location_text:
        return persian_digits(location_text)
    return "اعلام بعدی"


def format_events_list_message(events: list[dict]) -> str:
    lines = ["📅 هشتی‌های آینده", "یکی رو انتخاب کن تا بیشتر درباره‌اش بدونی و ثبت‌نام کنی 👇", ""]
    for index, event in enumerate(events, start=1):
        lines.append(
            f"{persian_digits(index)}. {format_event_label(int(event['event_number']))}"
            f" — {persian_digits(str(event['title']))}"
        )
    lines.extend(["", "روی دکمهٔ هشتی دلخواهت بزن 🎟️"])
    return "\n".join(lines)


def format_event_detail(
    *,
    event_number: int,
    title: str,
    time_mode: str,
    event_date: date | None,
    start_time: time | None,
    time_text: str | None,
    location_mode: str,
    location_title: str | None = None,
    location_address: str | None = None,
    location_text: str | None = None,
    entry_fee: int = 0,
    description: str | None = None,
    hosts: str | None = None,
    public_note: str | None = None,
) -> str:
    time_label = format_event_time(
        time_mode=time_mode,
        event_date=event_date,
        start_time=start_time,
        time_text=time_text,
    )
    location_label = format_event_location(
        location_mode=location_mode,
        location_title=location_title,
        location_address=location_address,
        location_text=location_text,
    )
    lines = [
        f"✨ {format_event_label(event_number)} — {persian_digits(title)}",
        "",
        f"🕒 زمان: {time_label}",
        f"📍 مکان: {location_label}",
    ]
    if hosts and hosts.strip():
        lines.append(f"🎙 میزبان: {hosts.strip()}")
    if entry_fee > 0:
        lines.append(f"💳 هزینهٔ ورودی: {format_toman(entry_fee)}")
    if description and description.strip():
        lines.append(f"\n📝 دربارهٔ این هشتی:\n{truncate_text(description, 320)}")
    if public_note and public_note.strip():
        lines.append(f"\n📌 توضیحات: {truncate_text(public_note, 220)}")
    lines.append("\nاگه دوست داری توی این هشتی کنارمون باشی، از دکمه‌های زیر ثبت‌نام کن 👇")
    return "\n".join(lines)


def format_welcome_message(*, is_guest_linked: bool, is_staff_linked: bool) -> str:
    lines = [
        "سلام! به ربات هشتی خوش اومدی 👋",
        "اینجا می‌تونی هشتی‌های آینده رو ببینی و برای خودت یا دوستات ثبت‌نام کنی. 🎟️",
        "",
    ]
    if is_guest_linked and is_staff_linked:
        lines.append("✅ حساب هشتی‌نشینی و حساب دبیر/مدیرت هر دو متصلن.")
    elif is_guest_linked:
        lines.append("✅ حساب هشتی‌نشینی‌ات متصله؛ ثبت رسید و پیگیری کیف پول هم از همین‌جا در دسترسه.")
    elif is_staff_linked:
        lines.append("✅ حساب دبیر/مدیرت به ربات متصله.")
    else:
        lines.append(
            "برای دیدن هشتی‌ها نیازی به اتصال حساب نیست. اگه می‌خوای رسید ثبت کنی یا "
            "کیف پولت رو ببینی، «اتصال حساب» رو بزن. 🔗"
        )
    lines.extend(["", "از دکمه‌های پایین شروع کن 👇"])
    return "\n".join(lines)


def format_onboarding_message() -> str:
    return (
        "سلام! به ربات هشتی خوش اومدی 👋🌱\n\n"
        "برای شروع، شمارهٔ خودت رو با دکمهٔ پایین بفرست تا حسابت رو توی سایت هشتی "
        "پیدا کنیم. 📱\n\n"
        "🔒 شماره‌ات فقط برای شناسایی حساب هشتی‌نشینی تو استفاده می‌شه."
    )


def format_help_message(
    *,
    platform: str,
    support_link: str | None = None,
    support_phone: str | None = None,
) -> str:
    link_hint = (
        "«ارسال شماره تماس» یا «کد اتصال ۸ کاراکتری» از وب‌سایت"
        if platform == "bale"
        else "«ارسال شماره تماس» یا «لینک اتصال یک‌بارمصرف» از وب‌سایت"
    )
    lines = [
        "❓ راهنمای استفاده از ربات هشتی:",
        "",
        "• 📅 هشتی‌های آینده: مشاهده و ثبت‌نام خودت یا خودت و همراهانت (در مجموع تا ۲۰ نفر).",
        f"• 🔗 اتصال حساب: برای ثبت رسید، دیدن وضعیت مالی و تسویه، حساب هشتی‌نشینی‌ات رو با "
        f"{link_hint} وصل کن.",
        "• 💳 شارژ کیف پول: رسید واریزت رو بفرست؛ بعد از تأیید، اعتبارت اضافه می‌شه "
        "و خودت انتخاب می‌کنی برای کدوم هشتی مصرف بشه.",
        "• 👛 پرداخت هشتی‌ها: هشتی رو انتخاب کن و با کیف پول تسویه کن یا همون‌جا رسید بذار. "
        "رسیدِ مخصوص هشتی بعد از تأیید، تا سقف مبلغش بدهی همون هشتی رو کم می‌کنه؛ "
        "اضافهٔ مبلغ در کیف پولت می‌مونه.",
        "• 🔄 شروع مجدد: هر وقت خواستی به منوی اصلی برگردی، «شروع مجدد» رو بزن "
        "یا /start رو بفرست.",
    ]
    support_lines: list[str] = []
    if support_link and support_link.strip():
        support_lines.append(f"پشتیبانی: {support_link.strip()}")
    if support_phone and support_phone.strip():
        support_lines.append(f"شماره تماس پشتیبانی: {support_phone.strip()}")
    if support_lines:
        lines.append("")
        lines.extend(support_lines)
    return "\n".join(lines)


def format_group_draft_summary(
    event_number: int,
    event_title: str,
    members: list[dict],
    *,
    self_member: dict | None = None,
) -> str:
    lines = [
        f"📝 فهرست ثبت‌نام {format_event_label(event_number)}"
        f" — {persian_digits(event_title)}"
    ]
    if self_member is not None:
        self_name = f"{self_member['first_name']} {self_member['last_name']}".strip()
        lines.append(f"خودت: {self_name} — {persian_digits(self_member['phone'])}")
        lines.append("\nهمراهان:")
    if not members:
        lines.append("هنوز همراهی اضافه نکردی.")
    else:
        for index, member in enumerate(members, start=1):
            full_name = f"{member['first_name']} {member['last_name']}".strip()
            lines.append(
                f"{persian_digits(index)}. {full_name} — {persian_digits(member['phone'])}"
            )
        lines.append("\nهمه‌چیز درسته؟ ثبت نهایی رو بزن؛ اگر نه، فهرست رو ویرایش کن 👇")
    return "\n".join(lines)


def format_group_registration_result(
    event_number: int, event_title: str, members: list[dict], results: list[dict]
) -> str:
    lines = [
        f"🎟️ نتیجهٔ ثبت‌نام {format_event_label(event_number)}"
        f" — {persian_digits(event_title)}"
    ]
    for item in results:
        idx = item["index"]
        member = members[idx]
        full_name = f"{member['first_name']} {member['last_name']}".strip()
        phone = persian_digits(member["phone"])
        if item["status"] == "created":
            lines.append(f"✅ {full_name} ({phone}): ثبت‌نام با موفقیت انجام شد.")
        elif item["status"] == "already_registered":
            lines.append(f"✅ {full_name} ({phone}): از قبل ثبت‌نام شده بود.")
        else:
            reason = ERROR_MESSAGES.get(item.get("code", ""), "خطا در ثبت‌نام")
            lines.append(f"❌ {full_name} ({phone}): {reason}")
    lines.append("\nتو هشتی می‌بینیمت ☕" if all(
        item["status"] in {"created", "already_registered"} for item in results
    ) else "\nموارد ناموفق رو بررسی کن و اگر خواستی دوباره تلاش کن.")
    return "\n".join(lines)


def format_card_payment_instructions(
    *, card_number: str | None, card_holder: str | None,
    event_number: int | None = None, event_title: str = ""
) -> str:
    lines = [
        (f"💳 ثبت رسید برای {format_event_label(event_number)} — "
         f"{escape(persian_digits(event_title))}"
         if event_number is not None else "💳 شارژ مستقل کیف پول")
    ]
    if card_number or card_holder:
        lines.append(
            f"💳 شماره کارت هشتی: <code>{escape(card_number.strip())}</code>"
            if card_number else "💳 شماره کارت هشتی: —"
        )
        lines.append(f"👤 به نام: {escape(card_holder.strip()) if card_holder else '—'}")
    lines.append(
        "بعد از تأیید، تا سقف مبلغ رسید از بدهی همین هشتی کم می‌شه؛ اضافه‌اش در کیف پولت می‌مونه."
        if event_number is not None else
        "بعد از تأیید، کیف پولت شارژ می‌شه؛ هیچ هشتی‌ای خودکار تسویه نمی‌شه."
    )
    lines.append("\nچقدر واریز کردی؟ مبلغ رو به تومان و بدون اعشار بنویس 👇")
    return "\n".join(lines)


def format_wallet_overview(*, balance: int, registrations: list[dict]) -> str:
    lines = ["👛 کیف پول هشتی‌نشینی تو", f"موجودی فعلی: {format_toman(balance)}"]
    if not registrations:
        lines.append("هنوز ثبت‌نامی برات ثبت نشده. از «هشتی‌های آینده» شروع کن 🌱")
    else:
        lines.append("\nهشتی‌های تو:")
        for reg in registrations:
            reg_status = REGISTRATION_STATUS_LABELS.get(reg["status"], reg["status"])
            att_label = ATTENDANCE_LABELS.get(reg["attendance"], reg["attendance"])
            lines.append(
                f"• {format_event_label(int(reg['event_number']))}"
                f" — {persian_digits(str(reg['event_title']))} "
                f"({reg_status} | حضور: {att_label} | بدهی: {format_toman(reg['debt'])})"
            )
    return "\n".join(lines)


def format_registration_finance_detail(
    *, balance: int, reg: dict, card_number: str | None = None,
    card_holder: str | None = None,
) -> str:
    debt = int(reg["debt"])
    can_settle = reg["status"] == "active" and not reg.get("is_cancelled")
    payable = min(debt, balance) if can_settle else 0
    lines = [
        f"👛 وضعیت مالی {format_event_label(int(reg['event_number']))}"
        f" — {escape(persian_digits(str(reg['event_title'])))}",
        f"وضعیت ثبت‌نام: {REGISTRATION_STATUS_LABELS.get(reg['status'], reg['status'])}",
        f"وضعیت حضور: {ATTENDANCE_LABELS.get(reg['attendance'], reg['attendance'])}",
        f"مجموع هزینه‌های فعال: {format_toman(int(reg['active_charges']))}",
        f"تخفیف‌های فعال: {format_toman(int(reg['active_discounts']))}",
        f"تسویه‌های انجام‌شده: {format_toman(int(reg['active_settlements']))}",
        f"ماندهٔ بدهی: {format_toman(debt)}",
        f"موجودی کیف پول: {format_toman(balance)}",
    ]
    if card_number or card_holder:
        lines.extend([
            (
                f"\n💳 شماره کارت هشتی: <code>{escape(card_number.strip())}</code>"
                if card_number else "\n💳 شماره کارت هشتی: —"
            ),
            f"👤 به نام: {escape(card_holder.strip()) if card_holder else '—'}",
        ])
    if payable > 0:
        lines.append(f"حداکثر مبلغ قابل تسویه از کیف پول: {format_toman(payable)}")
    elif debt == 0:
        lines.append("بدهی این هشتی صفره ✅")
    elif balance == 0:
        lines.append("کیف پولت فعلاً خالیه؛ اول رسید واریزت رو ثبت کن 💳")
    return "\n".join(lines)
