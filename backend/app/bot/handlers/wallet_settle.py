"""Handlers for guest wallet/financial overview and atomic min(debt, balance) settlement."""

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.bot import Platform
from app.bot.clients.base import BotPlatformClient, NormalizedUpdate
from app.bot.fsm import BotState, locked_conversation
from app.bot.handlers.common import answer_callback_safely, send_home_menu
from app.bot.keyboards import settle_confirm_keyboard, wallet_registrations_keyboard
from app.bot.messages import (
    ERROR_MESSAGES,
    PAYMENT_STATUS_LABELS,
    format_event_label,
    format_registration_finance_detail,
    format_toman,
    format_wallet_overview,
    persian_digits,
)
from app.models import Event, Registration
from app.repositories import bot as bot_repo
from app.repositories import finance as finance_repo
from app.repositories import payments as payments_repo
from app.services.actor import GuestActorContext, active_bot_guest_context
from app.services.finance import FinanceError, registration_finance
from app.services.public import get_public_settings
from app.services.settlements import settle_registration

RECENT_RECEIPTS_LIMIT = 5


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


def _load_guest_registrations(session: Session, guest_id: int) -> list[dict]:
    rows = session.execute(
        select(Registration, Event)
        .join(Event, Event.id == Registration.event_id)
        .where(Registration.guest_id == guest_id)
        .order_by(Event.event_number.desc(), Registration.id.desc())
    ).all()
    items: list[dict] = []
    for reg, event in rows:
        state = registration_finance(session, reg.id)
        items.append(
            {
                "id": reg.id,
                "event_id": event.id,
                "event_number": event.event_number,
                "event_title": event.title,
                "status": reg.status,
                "attendance": reg.attendance,
                "is_cancelled": event.is_cancelled,
                "active_charges": state.active_charges,
                "active_discounts": state.active_discounts,
                "active_settlements": state.active_settlements,
                "debt": state.debt,
            }
        )
    return items


def _load_guest_registration_detail(
    session: Session, *, guest_id: int, registration_id: int
) -> tuple[int, dict | None]:
    wallet = finance_repo.wallet_by_guest(session, guest_id)
    balance = int(wallet.balance) if wallet is not None else 0
    row = session.execute(
        select(Registration, Event)
        .join(Event, Event.id == Registration.event_id)
        .where(Registration.id == registration_id, Registration.guest_id == guest_id)
    ).first()
    if row is None:
        return balance, None
    reg, event = row
    state = registration_finance(session, reg.id)
    return balance, {
        "id": reg.id,
        "event_id": event.id,
        "event_number": event.event_number,
        "event_title": event.title,
        "status": reg.status,
        "attendance": reg.attendance,
        "is_cancelled": event.is_cancelled,
        "active_charges": state.active_charges,
        "active_discounts": state.active_discounts,
        "active_settlements": state.active_settlements,
        "debt": state.debt,
    }


def _format_recent_receipts(receipts: list[dict]) -> str:
    if not receipts:
        return ""
    lines = ["🧾 آخرین رسیدهای واریزت:"]
    for item in receipts[:RECENT_RECEIPTS_LIMIT]:
        status_label = PAYMENT_STATUS_LABELS.get(item["status"], item["status"])
        line = f"• {format_toman(int(item['amount']))} — {status_label}"
        if item["status"] == "rejected" and item.get("reject_reason"):
            line += f" (دلیل: {item['reject_reason']})"
        lines.append(line)
    return "\n".join(lines)


def _send_wallet_overview(
    session_factory: sessionmaker[Session],
    client: BotPlatformClient,
    *,
    platform: Platform,
    chat_id: int,
    user_id: int,
) -> None:
    with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
        h.reset_to_idle()

    with session_factory() as session:
        actor, err_code = _resolve_active_guest(
            session, platform=platform, platform_user_id=user_id
        )
        if err_code is not None or actor is None:
            balance = 0
            registrations: list[dict] = []
            receipts: list[dict] = []
        else:
            wallet = finance_repo.wallet_by_guest(session, actor.owner_guest_id)
            balance = int(wallet.balance) if wallet is not None else 0
            registrations = _load_guest_registrations(session, actor.owner_guest_id)
            payment_rows = payments_repo.guest_payments(session, actor.owner_guest_id)
            receipts = [
                {
                    "amount": row.amount,
                    "status": row.status,
                    "reject_reason": row.reject_reason,
                }
                for row in payment_rows[:RECENT_RECEIPTS_LIMIT]
            ]

    if err_code is not None:
        send_home_menu(
            session_factory,
            client,
            platform=platform,
            chat_id=chat_id,
            user_id=user_id,
            prefix=ERROR_MESSAGES.get(err_code, ERROR_MESSAGES["link_required"]),
        )
        return

    text = format_wallet_overview(balance=balance, registrations=registrations)
    receipts_block = _format_recent_receipts(receipts)
    if receipts_block:
        text = f"{text}\n\n{receipts_block}"
    if registrations:
        text += "\n\nبرای دیدن جزئیات یا تسویه، هشتی مورد نظرت رو انتخاب کن 👇"

    client.send_message(
        chat_id,
        text,
        reply_markup=wallet_registrations_keyboard(registrations),
    )


def _map_settlement_error(code: str) -> str:
    if code == "insufficient_balance":
        return ERROR_MESSAGES["insufficient_balance"]
    if code == "settlement_exceeds_debt":
        return (
            "مبلغ بدهی این هشتی تغییر کرده یا قبلاً تسویه شده. "
            "یه بار دیگه وضعیت مالی رو ببین."
        )
    if code == "settlement_not_allowed":
        return "برای ثبت‌نام یا هشتیِ لغوشده نمی‌شه تسویه انجام داد."
    if code == "registration_not_found":
        return "ثبت‌نام مورد نظر پیدا نشد."
    return ERROR_MESSAGES.get(code, ERROR_MESSAGES["temporary_error"])


def _handle_callback(
    session_factory: sessionmaker[Session],
    update: NormalizedUpdate,
    client: BotPlatformClient,
) -> bool:
    if update.chat_id is None or update.from_user_id is None:
        return False
    data = update.callback_data or ""
    if data != "wl:menu" and not data.startswith("st:"):
        return False

    chat_id = update.chat_id
    user_id = update.from_user_id
    platform = update.platform

    if data == "wl:menu":
        answer_callback_safely(client, update.callback_query_id)
        _send_wallet_overview(
            session_factory, client, platform=platform, chat_id=chat_id, user_id=user_id
        )
        return True

    parts = data.split(":")

    # Show registration finance detail + settlement confirm button: st:show:{reg_id}
    if len(parts) == 3 and parts[1] in {"show", "event"}:
        if not parts[2].isdecimal():
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True
        registration_id = int(parts[2])

        with session_factory() as session:
            actor, err_code = _resolve_active_guest(
                session, platform=platform, platform_user_id=user_id
            )
            if err_code is None and actor is not None:
                if parts[1] == "event":
                    registration_id = session.scalar(select(Registration.id).where(
                        Registration.event_id == registration_id,
                        Registration.guest_id == actor.owner_guest_id,
                    )) or 0
                balance, detail = _load_guest_registration_detail(
                    session, guest_id=actor.owner_guest_id, registration_id=registration_id
                )
                public_settings = get_public_settings(session)
            else:
                balance, detail = 0, None
                public_settings = {}

        if err_code is not None:
            with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
                h.reset_to_idle()
                if err_code == "link_required":
                    h.update_payload(payment_return=data)
            answer_callback_safely(client, update.callback_query_id)
            send_home_menu(
                session_factory,
                client,
                platform=platform,
                chat_id=chat_id,
                user_id=user_id,
                prefix=(
                    "🔗 برای این کار اول باید حساب کاربریت تو ربات رو به سایت هشتی متصل کنی.\n\n"
                    "👇 لطفاً دکمهٔ «اتصال حساب» رو از پایین بزن."
                    if err_code == "link_required"
                    else ERROR_MESSAGES.get(err_code, ERROR_MESSAGES["link_required"])
                ),
                include_welcome=err_code != "link_required",
            )
            return True

        if detail is None:
            with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
                h.reset_to_idle()
            answer_callback_safely(client, update.callback_query_id, "ثبت‌نام پیدا نشد")
            send_home_menu(
                session_factory,
                client,
                platform=platform,
                chat_id=chat_id,
                user_id=user_id,
                prefix="این ثبت‌نام برای حسابت پیدا نشد.",
            )
            return True

        can_settle = detail["status"] == "active" and not detail["is_cancelled"]
        payable = min(int(detail["debt"]), balance) if can_settle else 0

        nonce = ""
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if payable > 0:
                generated = h.set_state(
                    BotState.SETTLE_CONFIRM,
                    {
                        "registration_id": registration_id,
                        "event_id": detail["event_id"],
                        "payable_amount": payable,
                        "event_number": detail["event_number"],
                        "event_title": detail["event_title"],
                    },
                    generate_nonce=True,
                )
                nonce = generated or ""
            else:
                h.reset_to_idle()

        answer_callback_safely(client, update.callback_query_id)
        text = format_registration_finance_detail(
            balance=balance,
            reg=detail,
            card_number=public_settings.get("card_number"),
            card_holder=public_settings.get("account_holder"),
        )
        if not can_settle and int(detail["debt"]) > 0:
            text += "\nبرای ثبت‌نام یا هشتیِ لغوشده نمی‌شه تسویه انجام داد."
        client.send_message(
            chat_id,
            text,
            parse_mode="HTML",
            reply_markup=settle_confirm_keyboard(
                registration_id, nonce, payable_amount=payable,
                event_id=detail["event_id"] if can_settle and int(detail["debt"]) > 0 else None,
            ),
        )
        return True

    # Confirm idempotent settlement: st:ok:{reg_id}:{nonce}
    if len(parts) == 4 and parts[1] == "ok":
        if not parts[2].isdecimal():
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True
        registration_id = int(parts[2])
        nonce = parts[3]

        stale = False
        error_code: str | None = None
        settled_body: dict | None = None
        event_label = ""

        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (
            lock_session,
            h,
        ):
            if (
                h.state != BotState.SETTLE_CONFIRM
                or not h.verify_nonce(nonce)
                or h.payload.get("registration_id") != registration_id
            ):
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
                    amount = int(payload.get("payable_amount") or 0)
                    event_label = (
                        f"{format_event_label(int(payload['event_number']))}"
                        f" — {persian_digits(str(payload['event_title']))}"
                    )
                    if amount <= 0:
                        error_code = "zero_debt"
                    else:
                        key = f"bot:{platform}:settle:{registration_id}:{nonce}"
                        try:
                            with session_factory() as settle_session:
                                result = settle_registration(
                                    settle_session,
                                    registration_id=registration_id,
                                    amount=amount,
                                    actor=actor,
                                    key=key,
                                )
                            settled_body = result.body
                        except FinanceError as error:
                            error_code = error.code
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
                prefix=_map_settlement_error(error_code),
            )
            return True

        assert settled_body is not None
        status_note = (
            "بدهی این هشتی کامل تسویه شد ✅"
            if int(settled_body["debt"]) == 0
            else f"ماندهٔ بدهی این هشتی: {format_toman(int(settled_body['debt']))}"
        )
        msg = (
            "✅ تسویه از کیف پول انجام شد.\n"
            f"• هشتی: {event_label}\n"
            f"• مبلغ تسویه‌شده: {format_toman(int(settled_body['amount']))}\n"
            f"• {status_note}\n"
            f"• موجودی جدید کیف پول: {format_toman(int(settled_body['wallet_balance']))}"
        )
        if int(settled_body["debt"]) > 0:
            with session_factory() as session:
                registration = session.get(Registration, registration_id)
                event_id = registration.event_id
            client.send_message(chat_id, msg, reply_markup={"inline_keyboard": [
                [{"text": "🧾 ثبت رسید برای ماندهٔ این هشتی",
                  "callback_data": f"py:receipt:{event_id}"}],
                [{"text": "🏠 منوی اصلی", "callback_data": "mn:home"}],
            ]})
            return True
        send_home_menu(
            session_factory,
            client,
            platform=platform,
            chat_id=chat_id,
            user_id=user_id,
            prefix=msg,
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
    text = (update.text or "").strip()
    if text in {"/wallet", "/pay"}:
        _send_wallet_overview(
            session_factory,
            client,
            platform=update.platform,
            chat_id=update.chat_id,
            user_id=update.from_user_id,
        )
        return True
    return False


def handle_wallet_settle_update(
    session_factory: sessionmaker[Session],
    update: NormalizedUpdate,
    client: BotPlatformClient,
) -> bool:
    """Return True if the update was handled by wallet overview or settlement flows."""
    if update.kind == "callback_query":
        return _handle_callback(session_factory, update, client)
    if update.kind == "message":
        return _handle_message(session_factory, update, client)
    return False
