"""Handlers for staff receipt approval and rejection (with optional reason) in the bot."""

from sqlalchemy.orm import Session, sessionmaker

from app.bot import Platform
from app.bot.clients.base import BotPlatformClient, NormalizedUpdate
from app.bot.fsm import BotState, locked_conversation
from app.bot.handlers.common import answer_callback_safely
from app.bot.keyboards import reject_reason_keyboard
from app.bot.messages import ERROR_MESSAGES, PAYMENT_STATUS_LABELS, format_toman, persian_digits
from app.repositories import bot as bot_repo
from app.repositories import events as events_repo
from app.repositories import payments as payments_repo
from app.repositories import users as users_repo
from app.services.auth import Actor
from app.services.finance import FinanceError
from app.services.payment_review import review_payment

MAX_REJECT_REASON_LEN = 2000


def _clear_buttons_best_effort(
    client: BotPlatformClient, *, chat_id: int, message_id: int | None
) -> None:
    if message_id is None:
        return
    try:
        client.clear_reply_markup(chat_id, message_id)
    except Exception:
        pass


def _resolve_active_staff(
    session: Session, *, platform: Platform, platform_user_id: int
) -> Actor | None:
    links = bot_repo.active_links_for_platform_user(session, platform, platform_user_id)
    user_link = next((link for link in links if link.actor_type == "user"), None)
    if user_link is None or user_link.user_id is None:
        return None
    user = users_repo.get_user(session, user_link.user_id)
    if user is None or not user.is_active:
        return None
    return Actor(type="user", id=user.id, session_id=0, role=user.role)


def _staff_can_access_payment(session: Session, actor: Actor, payment_id: int) -> tuple[str, dict]:
    """Return ('ok'|'not_found'|'already_reviewed', info_dict)."""
    payment = payments_repo.get_payment(session, payment_id)
    if payment is None:
        return "not_found", {}
    if actor.role != "super_admin" and (
        payment.event_id is None
        or events_repo.event_secretary_id(session, payment.event_id, actor.id) is None
    ):
        return "not_found", {}
    if payment.status != "pending":
        return (
            "already_reviewed",
            {"status": payment.status, "reject_reason": payment.reject_reason},
        )
    return "ok", {"amount": payment.amount}


def _format_already_reviewed(payment_id: int, info: dict) -> str:
    status_label = PAYMENT_STATUS_LABELS.get(str(info.get("status") or ""), "بررسی‌شده")
    lines = [
        f"{ERROR_MESSAGES['payment_already_reviewed']} (رسید #{persian_digits(payment_id)})",
        f"وضعیت نهایی: {status_label}",
    ]
    if info.get("reject_reason"):
        lines.append(f"دلیل رد: {info['reject_reason']}")
    return "\n".join(lines)


def _run_review(
    session_factory: sessionmaker[Session],
    *,
    platform: Platform,
    user_id: int,
    payment_id: int,
    approve: bool,
    reason: str | None,
) -> tuple[str, dict]:
    """Execute review_payment with live staff authorization.

    Returns one of: ('ok', body), ('forbidden', {}), ('not_found', {}),
    ('already_reviewed', info), ('invalid_reason', {}).
    """
    with session_factory() as session:
        actor = _resolve_active_staff(session, platform=platform, platform_user_id=user_id)
        if actor is None:
            return "forbidden", {}
        session.rollback()
        action = "approve" if approve else "reject"
        key = f"bot:{platform}:{action}:{payment_id}:{actor.id}"
        try:
            result = review_payment(
                session,
                payment_id=payment_id,
                approve=approve,
                reason=reason,
                actor=actor,
                key=key,
                channel=platform,
            )
            return "ok", result.body
        except FinanceError as error:
            if error.code == "payment_already_reviewed":
                payment = payments_repo.get_payment(session, payment_id)
                info = (
                    {"status": payment.status, "reject_reason": payment.reject_reason}
                    if payment is not None
                    else {}
                )
                return "already_reviewed", info
            if error.code == "invalid_reject_reason":
                return "invalid_reason", {}
            if error.code in {"payment_not_found", "forbidden"}:
                return "not_found", {}
            raise


def _send_review_outcome(
    client: BotPlatformClient,
    *,
    chat_id: int,
    payment_id: int,
    approve: bool,
    outcome: str,
    info: dict,
    source_message_id: int | None,
    callback_query_id: str | None = None,
) -> None:
    if outcome == "forbidden":
        answer_callback_safely(client, callback_query_id, "دسترسی مجاز نیست")
        client.send_message(
            chat_id,
            "حساب دبیر/مدیر فعال و متصلی برای این اکانت پیدا نشد.",
        )
        return

    if outcome == "not_found":
        answer_callback_safely(client, callback_query_id, "دسترسی مجاز نیست")
        client.send_message(
            chat_id,
            "این رسید پیدا نشد یا اجازهٔ بررسی رسید این هشتی رو نداری.",
        )
        return

    if outcome == "already_reviewed":
        _clear_buttons_best_effort(client, chat_id=chat_id, message_id=source_message_id)
        answer_callback_safely(
            client, callback_query_id, ERROR_MESSAGES["payment_already_reviewed"]
        )
        client.send_message(chat_id, _format_already_reviewed(payment_id, info))
        return

    if outcome == "invalid_reason":
        answer_callback_safely(client, callback_query_id)
        client.send_message(
            chat_id,
            f"دلیل رد نباید بیشتر از {persian_digits(MAX_REJECT_REASON_LEN)} کاراکتر باشه.",
        )
        return

    # outcome == "ok"
    _clear_buttons_best_effort(client, chat_id=chat_id, message_id=source_message_id)
    if approve:
        answer_callback_safely(client, callback_query_id, "تأیید شد")
        wallet_balance = info.get("wallet_balance")
        balance_line = (
            f"\nموجودی جدید کیف پول مهمان: {format_toman(int(wallet_balance))}"
            if wallet_balance is not None
            else ""
        )
        client.send_message(
            chat_id,
            f"✅ رسید #{persian_digits(payment_id)} با موفقیت تأیید شد.{balance_line}\n"
            f"تسویهٔ خودکار همین هشتی: {format_toman(int(info.get('settled_amount') or 0))}",
        )
    else:
        answer_callback_safely(client, callback_query_id, "رد شد")
        reason = info.get("reject_reason")
        reason_line = f"\nدلیل ثبت‌شده: {reason}" if reason else "\n(بدون دلیل)"
        client.send_message(
            chat_id,
            f"❌ رسید #{persian_digits(payment_id)} رد شد.{reason_line}",
        )


def _handle_callback(
    session_factory: sessionmaker[Session],
    update: NormalizedUpdate,
    client: BotPlatformClient,
) -> bool:
    if update.chat_id is None or update.from_user_id is None:
        return False
    data = update.callback_data or ""
    if not data.startswith("pr:"):
        return False

    chat_id = update.chat_id
    user_id = update.from_user_id
    platform = update.platform
    parts = data.split(":")

    # Direct approve: pr:ok:{payment_id} (independent of flow_nonce!)
    if len(parts) == 3 and parts[1] == "ok":
        if not parts[2].isdecimal():
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True
        payment_id = int(parts[2])
        outcome, info = _run_review(
            session_factory,
            platform=platform,
            user_id=user_id,
            payment_id=payment_id,
            approve=True,
            reason=None,
        )
        _send_review_outcome(
            client,
            chat_id=chat_id,
            payment_id=payment_id,
            approve=True,
            outcome=outcome,
            info=info,
            source_message_id=update.message_id,
            callback_query_id=update.callback_query_id,
        )
        return True

    # Start reject flow: pr:no:{payment_id} (independent of flow_nonce!)
    if len(parts) == 3 and parts[1] == "no":
        if not parts[2].isdecimal():
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True
        payment_id = int(parts[2])
        with session_factory() as session:
            actor = _resolve_active_staff(session, platform=platform, platform_user_id=user_id)
            if actor is None:
                access_status, info = "forbidden", {}
            else:
                access_status, info = _staff_can_access_payment(session, actor, payment_id)

        if access_status != "ok":
            _send_review_outcome(
                client,
                chat_id=chat_id,
                payment_id=payment_id,
                approve=False,
                outcome=access_status,
                info=info,
                source_message_id=update.message_id,
                callback_query_id=update.callback_query_id,
            )
            return True

        overwrote_flow = False
        nonce: str | None = None
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if h.state != BotState.IDLE:
                overwrote_flow = True
            nonce = h.set_state(
                BotState.REVIEW_REJECT_REASON,
                {"payment_id": payment_id, "source_message_id": update.message_id},
                generate_nonce=True,
            )

        assert nonce is not None
        answer_callback_safely(client, update.callback_query_id)
        prefix = "⚠️ گفتگوی ناتمام قبلیت لغو شد.\n\n" if overwrote_flow else ""
        client.send_message(
            chat_id,
            f"{prefix}دلیل رد رسید #{persian_digits(payment_id)} رو بنویس و بفرست، "
            "یا اگه می‌خوای بدون دلیل ردش کنی دکمهٔ زیر رو بزن 👇",
            reply_markup=reject_reason_keyboard(payment_id, nonce),
        )
        return True

    # Reject without reason: pr:nr:{payment_id}:{nonce}
    if len(parts) == 4 and parts[1] == "nr":
        if not parts[2].isdecimal():
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True
        payment_id = int(parts[2])
        nonce = parts[3]
        stale = False
        outcome = "ok"
        info: dict = {}
        source_message_id: int | None = None

        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if (
                h.state != BotState.REVIEW_REJECT_REASON
                or not h.verify_nonce(nonce)
                or h.payload.get("payment_id") != payment_id
            ):
                stale = True
            else:
                source_message_id = h.payload.get("source_message_id")
                outcome, info = _run_review(
                    session_factory,
                    platform=platform,
                    user_id=user_id,
                    payment_id=payment_id,
                    approve=False,
                    reason=None,
                )
                h.reset_to_idle()

        if stale:
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True

        _send_review_outcome(
            client,
            chat_id=chat_id,
            payment_id=payment_id,
            approve=False,
            outcome=outcome,
            info=info,
            source_message_id=source_message_id,
            callback_query_id=update.callback_query_id,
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
    user_id = update.from_user_id
    platform = update.platform
    text = (update.text or "").strip()

    with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
        state = h.state
        payload = h.payload
        nonce = h.flow_nonce

    if state != BotState.REVIEW_REJECT_REASON:
        return False

    payment_id = int(payload["payment_id"])
    if not text:
        client.send_message(
            chat_id,
            "لطفاً دلیل رد رو به‌صورت متن بنویس یا دکمهٔ «ثبت رد بدون دلیل» رو بزن 👇",
            reply_markup=reject_reason_keyboard(payment_id, nonce or ""),
        )
        return True

    if len(text) > MAX_REJECT_REASON_LEN:
        client.send_message(
            chat_id,
            f"دلیل رد نباید بیشتر از {persian_digits(MAX_REJECT_REASON_LEN)} کاراکتر باشه.",
            reply_markup=reject_reason_keyboard(payment_id, nonce or ""),
        )
        return True

    outcome = "ok"
    info: dict = {}
    source_message_id: int | None = None
    still_in_state = True
    with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
        if h.state != BotState.REVIEW_REJECT_REASON or h.payload.get("payment_id") != payment_id:
            still_in_state = False
        else:
            source_message_id = h.payload.get("source_message_id")
            outcome, info = _run_review(
                session_factory,
                platform=platform,
                user_id=user_id,
                payment_id=payment_id,
                approve=False,
                reason=text,
            )
            h.reset_to_idle()

    if not still_in_state:
        return True

    _send_review_outcome(
        client,
        chat_id=chat_id,
        payment_id=payment_id,
        approve=False,
        outcome=outcome,
        info=info,
        source_message_id=source_message_id,
    )
    return True


def handle_payment_review_update(
    session_factory: sessionmaker[Session],
    update: NormalizedUpdate,
    client: BotPlatformClient,
) -> bool:
    """Return True if the update was handled by staff payment review flows."""
    if update.kind == "callback_query":
        return _handle_callback(session_factory, update, client)
    if update.kind == "message":
        return _handle_message(session_factory, update, client)
    return False
