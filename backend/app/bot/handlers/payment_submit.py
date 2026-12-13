"""Handlers for guest payment receipt submission via Telegram and Bale."""

from dataclasses import replace
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session, sessionmaker

from app.bot import Platform
from app.bot.clients.base import BotPlatformClient, FileAttachment, NormalizedUpdate
from app.bot.fsm import BotState, locked_conversation
from app.bot.handlers.common import answer_callback_safely, send_home_menu
from app.bot.keyboards import (
    cancel_only_keyboard,
    payment_confirm_keyboard,
    payment_events_keyboard,
)
from app.bot.media import BotMediaError, download_and_validate_receipt
from app.bot.messages import (
    ERROR_MESSAGES,
    format_card_payment_instructions,
    format_event_label,
    format_toman,
    persian_digits,
)
from app.repositories import bot as bot_repo
from app.services.actor import GuestActorContext, active_bot_guest_context
from app.services.finance import FinanceError
from app.services.guest_portal import my_registrations
from app.services.payments import submit_from_bytes
from app.services.public import get_public_settings

MAX_PAYMENT_AMOUNT = 10_000_000_000
MAX_TRACKING_CODE_LEN = 200
PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def _parse_amount(raw: str) -> int | None:
    cleaned = raw.translate(PERSIAN_DIGITS)
    for ch in (" ", "\t", ",", "٬", "،", "_"):
        cleaned = cleaned.replace(ch, "")
    if not cleaned or not cleaned.isdecimal():
        return None
    value = int(cleaned)
    if value <= 0 or value > MAX_PAYMENT_AMOUNT:
        return None
    return value


def _resolve_active_guest(
    session: Session, *, platform: Platform, platform_user_id: int
) -> tuple[GuestActorContext | None, str | None]:
    links = bot_repo.active_links_for_platform_user(session, platform, platform_user_id)
    guest_link = next((link for link in links if link.actor_type == "guest"), None)
    if guest_link is None:
        return None, "link_required"
    actor = active_bot_guest_context(session, guest_link)
    if actor is None:
        return None, "account_inactive"
    return actor, None


def _eligible_registrations(session: Session, guest_id: int) -> list[dict]:
    rows = my_registrations(session, guest_id)
    return [
        {
            "event_id": row["event_id"],
            "event_number": row["event_number"],
            "event_title": row["title"],
        }
        for row in rows
        if not row["is_cancelled"]
    ]


def _start_payment_flow(
    session_factory: sessionmaker[Session],
    client: BotPlatformClient,
    *,
    platform: Platform,
    chat_id: int,
    user_id: int,
) -> None:
    with session_factory() as session:
        actor, err_code = _resolve_active_guest(
            session, platform=platform, platform_user_id=user_id
        )
        eligible = _eligible_registrations(session, actor.owner_guest_id) if actor else []

    if err_code is not None or actor is None:
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle()
        send_home_menu(
            session_factory,
            client,
            platform=platform,
            chat_id=chat_id,
            user_id=user_id,
            prefix=ERROR_MESSAGES.get(err_code or "link_required", ERROR_MESSAGES["link_required"]),
        )
        return

    if not eligible:
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle()
        send_home_menu(
            session_factory,
            client,
            platform=platform,
            chat_id=chat_id,
            user_id=user_id,
            prefix=ERROR_MESSAGES["no_active_registration"],
        )
        return

    with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
        h.set_state(
            BotState.PAY_SELECT_EVENT,
            {"allowed_event_ids": [item["event_id"] for item in eligible]},
        )

    client.send_message(
        chat_id,
        "💳 برای کدوم هشتی واریز کردی؟ از فهرست زیر انتخابش کن 👇",
        reply_markup=payment_events_keyboard(eligible),
    )


def _format_payment_confirm(payload: dict) -> str:
    ev_label = (
        f"{format_event_label(int(payload['event_number']))}"
        f" — {persian_digits(str(payload['event_title']))}"
    ) if payload.get("event_id") is not None else "شارژ مستقل کیف پول"
    lines = [
        "🧾 یه بار اطلاعات رسیدت رو چک کن:",
        f"• هشتی: {ev_label}",
        f"• مبلغ: {format_toman(int(payload['amount']))}",
    ]
    has_file = bool(payload.get("file_id"))
    tracking = payload.get("tracking_code")
    if has_file and tracking:
        lines.append(f"• مدرک: تصویر رسید + کد پیگیری ({tracking})")
    elif has_file:
        lines.append("• مدرک: تصویر رسید")
    else:
        lines.append(f"• کد پیگیری: {tracking}")
    lines.append("\nهمه‌چیز درسته؟ «ثبت نهایی رسید» رو بزن ✅")
    return "\n".join(lines)


def _map_submit_error(code: str) -> str:
    if code == "active_registration_required":
        return ERROR_MESSAGES["no_active_registration"]
    if code == "invalid_amount_or_tracking_code":
        return ERROR_MESSAGES["invalid_amount"]
    if code in {"invalid_receipt_type", "invalid_receipt_image"}:
        return ERROR_MESSAGES["invalid_receipt_image"]
    return ERROR_MESSAGES.get(code, ERROR_MESSAGES["temporary_error"])


def _handle_callback(
    session_factory: sessionmaker[Session],
    update: NormalizedUpdate,
    client: BotPlatformClient,
) -> bool:
    if update.chat_id is None or update.from_user_id is None:
        return False
    data = update.callback_data or ""
    if not data.startswith("py:"):
        return False

    chat_id = update.chat_id
    user_id = update.from_user_id
    platform = update.platform
    parts = data.split(":")

    if data == "py:topup":
        with session_factory() as session:
            actor, error = _resolve_active_guest(
                session, platform=platform, platform_user_id=user_id,
            )
            settings = get_public_settings(session)
        answer_callback_safely(client, update.callback_query_id)
        if actor is None:
            send_home_menu(session_factory, client, platform=platform, chat_id=chat_id,
                           user_id=user_id, prefix=ERROR_MESSAGES[error or "link_required"],
                           include_welcome=False)
            return True
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.set_state(BotState.PAY_AMOUNT, {"event_id": None})
        client.send_message(chat_id, format_card_payment_instructions(
            card_number=settings.get("card_number"), card_holder=settings.get("account_holder"),
        ), reply_markup=cancel_only_keyboard(), parse_mode="HTML")
        return True

    if data == "py:start":
        answer_callback_safely(client, update.callback_query_id)
        _start_payment_flow(
            session_factory, client, platform=platform, chat_id=chat_id, user_id=user_id
        )
        return True

    # Event selected: py:ev:{event_id}
    if len(parts) == 3 and parts[1] in {"ev", "receipt"}:
        if not parts[2].isdecimal():
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True
        event_id = int(parts[2])

        with session_factory() as session:
            actor, err_code = _resolve_active_guest(
                session, platform=platform, platform_user_id=user_id
            )
            eligible = _eligible_registrations(session, actor.owner_guest_id) if actor else []
            pub_settings = get_public_settings(session)

        if err_code is not None or actor is None:
            with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
                h.reset_to_idle()
            answer_callback_safely(client, update.callback_query_id)
            send_home_menu(
                session_factory,
                client,
                platform=platform,
                chat_id=chat_id,
                user_id=user_id,
                prefix=ERROR_MESSAGES.get(
                    err_code or "link_required", ERROR_MESSAGES["link_required"]
                ),
            )
            return True

        chosen = next((item for item in eligible if item["event_id"] == event_id), None)
        if chosen is None:
            with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
                h.reset_to_idle()
            answer_callback_safely(client, update.callback_query_id)
            send_home_menu(
                session_factory,
                client,
                platform=platform,
                chat_id=chat_id,
                user_id=user_id,
                prefix=ERROR_MESSAGES["no_active_registration"],
            )
            return True

        stale = False
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if parts[1] == "ev" and h.state != BotState.PAY_SELECT_EVENT:
                stale = True
            else:
                h.set_state(
                    BotState.PAY_AMOUNT,
                    {
                        "event_id": chosen["event_id"],
                        "event_number": chosen["event_number"],
                        "event_title": chosen["event_title"],
                    },
                )
        if stale:
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True

        answer_callback_safely(client, update.callback_query_id)
        instructions = format_card_payment_instructions(
            card_number=pub_settings.get("card_number"),
            card_holder=pub_settings.get("account_holder"),
            event_number=chosen["event_number"],
            event_title=chosen["event_title"],
        )
        client.send_message(
            chat_id, instructions, reply_markup=cancel_only_keyboard(), parse_mode="HTML"
        )
        return True

    # Final idempotent submit: py:ok:{nonce}
    if len(parts) == 3 and parts[1] == "ok":
        nonce = parts[2]
        # Pre-check conversation outside download so stale clicks never trigger network I/O.
        file_attachment: FileAttachment | None = None
        with session_factory() as session:
            conv = bot_repo.conversation_by_chat(session, platform, chat_id)
            if (
                conv is None
                or conv.expires_at <= datetime.now(UTC)
                or conv.state != BotState.PAY_CONFIRM
                or not conv.flow_nonce
                or conv.flow_nonce != nonce
            ):
                answer_callback_safely(
                    client, update.callback_query_id, ERROR_MESSAGES["stale_button"]
                )
                return True
            payload_preview = dict(conv.payload_json or {})
            if payload_preview.get("file_id"):
                kind = (
                    "document"
                    if payload_preview.get("attachment_kind") == "document"
                    else "photo"
                )
                file_attachment = FileAttachment(
                    file_id=str(payload_preview["file_id"]),
                    kind=kind,  # type: ignore[arg-type]
                    file_size=payload_preview.get("file_size"),
                )

        # Download & validate image strictly OUTSIDE DB lock/transaction.
        image_bytes: bytes | None = None
        content_type: str | None = None
        if file_attachment is not None:
            try:
                image_bytes, content_type = download_and_validate_receipt(client, file_attachment)
            except BotMediaError as error:
                with locked_conversation(
                    session_factory, platform=platform, chat_id=chat_id
                ) as (_, h):
                    h.reset_to_idle()
                answer_callback_safely(client, update.callback_query_id)
                send_home_menu(
                    session_factory,
                    client,
                    platform=platform,
                    chat_id=chat_id,
                    user_id=user_id,
                    prefix=ERROR_MESSAGES.get(error.code, ERROR_MESSAGES["invalid_receipt_image"]),
                )
                return True

        stale = False
        error_code: str | None = None
        submitted_amount: int | None = None
        submitted_event_label: str | None = None

        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (
            lock_session,
            h,
        ):
            if h.state != BotState.PAY_CONFIRM or not h.verify_nonce(nonce):
                stale = True
            else:
                actor, auth_err = _resolve_active_guest(
                    lock_session, platform=platform, platform_user_id=user_id
                )
                if auth_err is not None or actor is None:
                    error_code = auth_err or "link_required"
                    h.reset_to_idle()
                else:
                    payload = h.payload
                    event_id = int(payload["event_id"]) if payload.get("event_id") else None
                    amount = int(payload["amount"])
                    tracking_code = payload.get("tracking_code")
                    submitted_amount = amount
                    submitted_event_label = (
                        f"{format_event_label(int(payload['event_number']))}"
                        f" — {persian_digits(str(payload['event_title']))}"
                    ) if event_id is not None else "شارژ مستقل کیف پول"
                    try:
                        with session_factory() as pay_session:
                            submit_from_bytes(
                                pay_session,
                                actor,
                                event_id=event_id,
                                amount=amount,
                                tracking_code=tracking_code,
                                image_bytes=image_bytes,
                                content_type=content_type,
                                key=f"bot:{platform}:pay:{nonce}",
                                source=platform,
                            )
                    except FinanceError as error:
                        error_code = error.code
                    except HTTPException as error:
                        error_code = (
                            error.detail if isinstance(error.detail, str) else "temporary_error"
                        )
                    h.reset_to_idle()

        if stale:
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True

        answer_callback_safely(client, update.callback_query_id)
        if error_code is not None:
            send_home_menu(
                session_factory,
                client,
                platform=platform,
                chat_id=chat_id,
                user_id=user_id,
                prefix=_map_submit_error(error_code),
            )
            return True

        assert submitted_amount is not None and submitted_event_label is not None
        success_text = (
            "✅ رسیدت ثبت شد و برای بررسی دبیران و مدیران هشتی فرستاده شد.\n"
            f"• هشتی: {submitted_event_label}\n"
            f"• مبلغ: {format_toman(submitted_amount)}\n"
            "• وضعیت: در انتظار بررسی ⏳\n"
            + ("بعد از تأیید، تا سقف مبلغ رسید از بدهی همین هشتی کم می‌شه؛ "
               "اضافه‌اش در کیف پولت می‌مونه."
               if event_id is not None else
               "بعد از تأیید، کیف پولت شارژ می‌شه؛ تسویهٔ هشتی‌ها با انتخاب خودته.")
        )
        send_home_menu(
            session_factory,
            client,
            platform=platform,
            chat_id=chat_id,
            user_id=user_id,
            prefix=success_text,
            include_welcome=False,
        )
        return True

    answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
    return True


def _handle_message(
    session_factory: sessionmaker[Session],
    update: NormalizedUpdate,
    client: BotPlatformClient,
) -> bool:
    if update.chat_id is None or update.from_user_id is None:
        return False

    chat_id = update.chat_id
    platform = update.platform
    text = (update.text or "").strip()

    if text == "/topup":
        return _handle_callback(session_factory, replace(
            update, kind="callback_query", callback_data="py:topup",
        ), client)
    if text == "/pay":
        return False

    with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
        state = h.state

    if state == BotState.PAY_AMOUNT:
        amount = _parse_amount(text)
        if amount is None:
            client.send_message(
                chat_id,
                ERROR_MESSAGES["invalid_amount"],
                reply_markup=cancel_only_keyboard(),
            )
            return True
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if h.state != BotState.PAY_AMOUNT:
                return True
            updated = h.payload
            updated["amount"] = amount
            h.set_state(BotState.PAY_EVIDENCE, updated)
        client.send_message(
            chat_id,
            "🧾 حالا تصویر رسید کارت‌به‌کارت رو بفرست یا کد پیگیری واریز رو بنویس.\n"
            "تصویر می‌تونه JPG، PNG، WebP یا HEIC باشه (تا ۵ مگابایت). "
            "اگه هم عکس و هم کد داری، کد رو در توضیح عکس بنویس 👇",
            reply_markup=cancel_only_keyboard(),
        )
        return True

    if state == BotState.PAY_EVIDENCE:
        tracking_code: str | None = text or None
        if tracking_code is not None and len(tracking_code) > MAX_TRACKING_CODE_LEN:
            client.send_message(
                chat_id,
                f"کد پیگیری خیلی طولانیه؛ بیشتر از {persian_digits(MAX_TRACKING_CODE_LEN)} "
                "کاراکتر نباشه.",
                reply_markup=cancel_only_keyboard(),
            )
            return True

        file_id: str | None = None
        file_size: int | None = None
        attachment_kind: str | None = None

        if update.attachment is not None:
            try:
                download_and_validate_receipt(client, update.attachment)
            except BotMediaError as error:
                client.send_message(
                    chat_id,
                    ERROR_MESSAGES.get(error.code, ERROR_MESSAGES["invalid_receipt_image"]),
                    reply_markup=cancel_only_keyboard(),
                )
                return True
            file_id = update.attachment.file_id
            file_size = update.attachment.file_size
            attachment_kind = update.attachment.kind
        elif tracking_code is None:
            client.send_message(
                chat_id,
                "برای ادامه، یه تصویر رسید یا کد پیگیری معتبر بفرست 👇",
                reply_markup=cancel_only_keyboard(),
            )
            return True

        confirm_payload: dict | None = None
        nonce: str | None = None
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if h.state != BotState.PAY_EVIDENCE:
                return True
            updated = h.payload
            updated["file_id"] = file_id
            updated["file_size"] = file_size
            updated["attachment_kind"] = attachment_kind
            updated["tracking_code"] = tracking_code
            nonce = h.set_state(BotState.PAY_CONFIRM, updated, generate_nonce=True)
            confirm_payload = updated

        assert confirm_payload is not None and nonce is not None
        client.send_message(
            chat_id,
            _format_payment_confirm(confirm_payload),
            reply_markup=payment_confirm_keyboard(nonce),
        )
        return True

    return False


def handle_payment_submit_update(
    session_factory: sessionmaker[Session],
    update: NormalizedUpdate,
    client: BotPlatformClient,
) -> bool:
    """Return True if the update was handled by payment receipt submission flows."""
    if update.kind == "callback_query":
        return _handle_callback(session_factory, update, client)
    if update.kind == "message":
        return _handle_message(session_factory, update, client)
    return False
