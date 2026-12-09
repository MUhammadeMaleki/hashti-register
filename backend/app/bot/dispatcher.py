"""Transactional outbox dispatcher with live recipient checks, backoff, recovery, and cleanup."""

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import BackgroundTasks, Request
from sqlalchemy.orm import Session, sessionmaker

from app.bot.clients.bale import BaleBotClient
from app.bot.clients.base import BotDeliveryClient, BotDeliveryError
from app.bot.clients.telegram import TelegramBotClient
from app.bot.messages import format_event_label, format_toman, persian_digits
from app.core.config import Settings
from app.repositories import auth as auth_repo
from app.repositories import bot as bot_repo
from app.repositories import events as events_repo
from app.repositories import payments as payments_repo
from app.repositories import users as users_repo
from app.services import payments as payments_service

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
RETRY_BACKOFF_MINUTES: tuple[int, ...] = (1, 3, 10, 30)
STUCK_PROCESSING_AGE = timedelta(minutes=2)

SOURCE_LABELS = {
    "public": "وب",
    "web": "وب",
    "telegram": "تلگرام",
    "bale": "بله",
}


@dataclass(frozen=True)
class OutboxJob:
    id: int
    platform: str
    bot_link_id: int
    chat_id: int
    event_type: str
    ref_entity_type: str
    ref_entity_id: int
    payload_json: dict


@dataclass
class DispatchSummary:
    recovered: int = 0
    claimed: int = 0
    sent: int = 0
    skipped: int = 0
    retried: int = 0
    dead: int = 0


def format_registration_created(payload: dict) -> str:
    event_number = payload.get("event_number")
    event_title = persian_digits(str(payload.get("event_title", "")))
    source = SOURCE_LABELS.get(payload.get("source", ""), str(payload.get("source", "")))
    members = payload.get("members") or []
    active_count = persian_digits(int(payload.get("active_count", 0)))
    ev_label = (
        format_event_label(int(event_number)) if event_number is not None else "هشتی"
    )
    header = f"{ev_label} — {event_title}"

    if len(members) == 1:
        member = members[0]
        guest_kind = "هشتی‌نشین جدید" if member.get("is_new_guest") else "مخاطب قبلی"
        full_name = f"{member.get('first_name', '')} {member.get('last_name', '')}".strip()
        return "\n".join(
            [
                "🎉 ثبت‌نام جدید",
                "",
                f"📌 {header}",
                f"👤 نام و نام خانوادگی: {full_name}",
                f"📱 موبایل: {member.get('phone', '')}",
                f"🏷 وضعیت مخاطب: {guest_kind}",
                f"🌐 منبع ثبت‌نام: {source}",
                "",
                f"👥 مجموع ثبت‌نام‌های فعال: {active_count} نفر",
            ]
        )

    success_count = persian_digits(int(payload.get("successful_count", len(members))))
    lines = [
        "🎉 ثبت‌نام گروهی جدید",
        "",
        f"📌 {header}",
        f"✅ تعداد ثبت‌نام موفق: {success_count} نفر",
        f"🌐 منبع ثبت‌نام: {source}",
        "",
    ]
    for index, member in enumerate(members, start=1):
        full_name = f"{member.get('first_name', '')} {member.get('last_name', '')}".strip()
        lines.append(f"{persian_digits(index)}. {full_name} — {member.get('phone', '')}")
    lines.extend(["", f"👥 مجموع ثبت‌نام‌های فعال: {active_count} نفر"])
    return "\n".join(lines)


def format_payment_submitted(payload: dict) -> tuple[str, dict]:
    payment_id = payload["payment_id"]
    event_number = payload.get("event_number")
    ev_label = (
        format_event_label(int(event_number)) if event_number is not None else "هشتی"
    )
    header = (f"{ev_label} — {persian_digits(str(payload.get('event_title', '')))}"
              if event_number is not None else "شارژ مستقل کیف پول")
    lines = [
        "💳 رسید پرداخت جدید",
        "",
        f"📌 {header}",
        f"👤 واریزکننده: {payload.get('guest_name', '')}",
        f"📱 موبایل: {payload.get('guest_phone', '')}",
        f"💰 مبلغ: {format_toman(int(payload.get('amount', 0)))}",
    ]
    tracking_code = payload.get("tracking_code")
    if tracking_code:
        lines.append(f"🔢 کد پیگیری: {tracking_code}")
    lines.append("⏳ وضعیت: در انتظار بررسی")
    reply_markup = {
        "inline_keyboard": [
            [
                {"text": "✅ تأیید", "callback_data": f"pr:ok:{payment_id}"},
                {"text": "❌ رد", "callback_data": f"pr:no:{payment_id}"},
            ]
        ]
    }
    return "\n".join(lines), reply_markup


def format_payment_reviewed(payload: dict) -> str:
    status = payload.get("status")
    amount = format_toman(int(payload.get("amount", 0)))
    event_number = payload.get("event_number")
    event_title = payload.get("event_title")
    event_line = (
        f"📌 هشتی: {format_event_label(int(event_number))} — {persian_digits(str(event_title))}"
        if event_number is not None
        else None
    )
    if status == "approved":
        lines = ["✅ رسید پرداختت تأیید شد!", ""]
        if event_line:
            lines.append(event_line)
        lines.append(f"💰 مبلغ: {amount}")
        if "settled_amount" in payload and event_line:
            lines.append(f"✅ تسویهٔ همین هشتی: {format_toman(int(payload['settled_amount']))}")
            if payload.get("remaining_debt") is not None:
                lines.append(f"🧾 ماندهٔ بدهی: {format_toman(int(payload['remaining_debt']))}")
            if not payload["settled_amount"]:
                lines.append("بدهی قابل‌تسویه‌ای نبود؛ مبلغ در کیف پولت باقی موند.")
        if payload.get("wallet_balance") is not None:
            lines.append(
                f"👛 موجودی جدید کیف پول: {format_toman(int(payload['wallet_balance']))}"
            )
        return "\n".join(lines)

    lines = ["❌ رسید پرداختت رد شد.", ""]
    if event_line:
        lines.append(event_line)
    lines.append(f"💰 مبلغ: {amount}")
    reject_reason = payload.get("reject_reason")
    if reject_reason:
        lines.append(f"📝 دلیل رد: {reject_reason}")
    return "\n".join(lines)


def _recipient_and_entity_valid(session: Session, job: OutboxJob) -> tuple[bool, str | None]:
    link = bot_repo.get_link(session, job.bot_link_id)
    if link is None or link.revoked_at is not None:
        return False, None

    if link.actor_type == "user":
        if link.user_id is None:
            return False, None
        user = users_repo.get_user(session, link.user_id)
        if user is None or not user.is_active:
            return False, None
        if job.event_type in {"registration_created", "payment_submitted"}:
            event_id = (
                job.ref_entity_id
                if job.event_type == "registration_created"
                else job.payload_json.get("event_id")
            )
            if user.role != "super_admin" and (
                event_id is None
                or events_repo.event_secretary_id(session, int(event_id), user.id) is None
            ):
                return False, None
    elif link.actor_type == "guest":
        if link.guest_id is None:
            return False, None
        account = auth_repo.guest_account_by_guest_id(session, link.guest_id)
        if account is not None and not account.is_active:
            return False, None
    else:
        return False, None

    receipt_name: str | None = None
    if job.event_type == "payment_submitted":
        payment = payments_repo.get_payment(session, job.ref_entity_id)
        if payment is None or payment.status != "pending":
            return False, None
        receipt_name = payment.display_receipt_path
    return True, receipt_name


def _load_receipt_bytes(display_receipt_path: str | None) -> bytes | None:
    if not display_receipt_path or Path(display_receipt_path).name != display_receipt_path:
        return None
    candidate = payments_service.RECEIPT_DIR / display_receipt_path
    try:
        return candidate.read_bytes() if candidate.is_file() else None
    except OSError:
        return None


def _deliver_job(
    client: BotDeliveryClient, job: OutboxJob, receipt_bytes: bytes | None
) -> int | None:
    if job.event_type == "registration_created":
        return client.send_message(job.chat_id, format_registration_created(job.payload_json))
    if job.event_type == "payment_submitted":
        text, reply_markup = format_payment_submitted(job.payload_json)
        if receipt_bytes is not None:
            return client.send_photo(
                job.chat_id,
                receipt_bytes,
                filename="receipt.jpg",
                caption=text,
                reply_markup=reply_markup,
            )
        return client.send_message(job.chat_id, text, reply_markup=reply_markup)
    if job.event_type == "payment_reviewed":
        return client.send_message(job.chat_id, format_payment_reviewed(job.payload_json))
    if job.event_type == "payment_buttons_clear":
        message_id = int(job.payload_json["message_id"])
        client.clear_reply_markup(job.chat_id, message_id)
        return None
    raise BotDeliveryError(f"unsupported_event_type:{job.event_type}", permanent=True)


def _execute_immediate_clear(
    session_factory: sessionmaker[Session],
    *,
    client: BotDeliveryClient,
    clear_outbox_id: int,
    chat_id: int,
    message_id: int,
    now_fn: Callable[[], datetime],
) -> None:
    try:
        client.clear_reply_markup(chat_id, message_id)
    except BotDeliveryError as error:
        if error.permanent:
            now = now_fn()
            with session_factory() as session, session.begin():
                row = bot_repo.outbox_for_update(session, clear_outbox_id)
                if row is not None and row.status == "pending":
                    row.status = "skipped"
                    row.attempt_count += 1
                    row.last_error = error.message[:1000]
                    row.updated_at = now
        return
    except Exception:
        return
    now = now_fn()
    with session_factory() as session, session.begin():
        row = bot_repo.outbox_for_update(session, clear_outbox_id)
        if row is not None and row.status == "pending":
            row.status = "sent"
            row.sent_at = now
            row.last_error = None
            row.updated_at = now


def dispatch_pending_outbox(
    session_factory: sessionmaker[Session],
    *,
    clients: Mapping[str, BotDeliveryClient],
    limit: int = 20,
    recover_stuck: bool = False,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> DispatchSummary:
    summary = DispatchSummary()
    if recover_stuck:
        now = now_fn()
        with session_factory() as session, session.begin():
            summary.recovered = bot_repo.recover_stuck_outbox(
                session, cutoff=now - STUCK_PROCESSING_AGE, now=now
            )

    available_platforms = tuple(sorted(clients.keys()))
    if not available_platforms:
        return summary

    # Short transaction 1: claim pending rows with SKIP LOCKED and release DB connection.
    now = now_fn()
    jobs: list[OutboxJob] = []
    with session_factory() as session, session.begin():
        claimed = bot_repo.claim_pending_outbox(
            session, limit=limit, now=now, platforms=available_platforms
        )
        for row in claimed:
            jobs.append(
                OutboxJob(
                    id=row.id,
                    platform=row.platform,
                    bot_link_id=row.bot_link_id,
                    chat_id=row.chat_id,
                    event_type=row.event_type,
                    ref_entity_type=row.ref_entity_type,
                    ref_entity_id=row.ref_entity_id,
                    payload_json=dict(row.payload_json),
                )
            )
    summary.claimed = len(jobs)

    for job in jobs:
        # Short transaction 2: live recipient & payment status validation prior to HTTP.
        now = now_fn()
        with session_factory() as session, session.begin():
            valid, receipt_name = _recipient_and_entity_valid(session, job)
            if not valid:
                row = bot_repo.outbox_for_update(session, job.id)
                if row is not None and row.status == "processing":
                    row.status = "skipped"
                    row.updated_at = now
                summary.skipped += 1
                continue

        receipt_bytes = (
            _load_receipt_bytes(receipt_name)
            if job.event_type == "payment_submitted" and job.payload_json.get("has_image")
            else None
        )
        client = clients[job.platform]

        # External HTTP call executes with NO open database transaction.
        try:
            sent_message_id = _deliver_job(client, job, receipt_bytes)
        except Exception as error:
            now = now_fn()
            permanent = isinstance(error, BotDeliveryError) and error.permanent
            retry_after = (
                error.retry_after_seconds if isinstance(error, BotDeliveryError) else None
            )
            error_text = (error.message if isinstance(error, BotDeliveryError) else str(error))[
                :1000
            ]
            with session_factory() as session, session.begin():
                row = bot_repo.outbox_for_update(session, job.id)
                if row is None:
                    continue
                row.attempt_count += 1
                row.last_error = error_text
                row.updated_at = now
                if permanent and job.event_type == "payment_buttons_clear":
                    row.status = "skipped"
                    summary.skipped += 1
                elif permanent or row.attempt_count >= MAX_ATTEMPTS:
                    row.status = "dead"
                    summary.dead += 1
                    logger.warning(
                        "Bot outbox %s (%s) moved to dead after %s attempts: %s",
                        row.id,
                        row.event_type,
                        row.attempt_count,
                        error_text,
                    )
                else:
                    delay = timedelta(minutes=RETRY_BACKOFF_MINUTES[row.attempt_count - 1])
                    if retry_after is not None and retry_after > 0:
                        delay = max(delay, timedelta(seconds=retry_after))
                    row.status = "pending"
                    row.next_retry_at = now + delay
                    summary.retried += 1
            continue

        # Short transaction 3: persist sent status + sent_message_id and check review race window.
        now = now_fn()
        immediate_clear_id: int | None = None
        with session_factory() as session, session.begin():
            row = bot_repo.outbox_for_update(session, job.id)
            if row is None:
                continue
            row.status = "sent"
            row.sent_message_id = sent_message_id
            row.sent_at = now
            row.last_error = None
            row.updated_at = now
            summary.sent += 1
            if job.event_type == "payment_submitted" and sent_message_id is not None:
                payment = payments_repo.get_payment(session, job.ref_entity_id)
                if payment is not None and payment.status != "pending":
                    immediate_clear_id = bot_repo.insert_outbox_if_absent(
                        session,
                        dedup_key=f"pay_clear:{payment.id}:{job.id}",
                        platform=job.platform,
                        bot_link_id=job.bot_link_id,
                        chat_id=job.chat_id,
                        event_type="payment_buttons_clear",
                        ref_entity_type="payment_submission",
                        ref_entity_id=payment.id,
                        parent_outbox_id=job.id,
                        payload_json={
                            "payment_id": payment.id,
                            "event_id": payment.event_id,
                            "status": payment.status,
                            "message_id": sent_message_id,
                        },
                        next_retry_at=now,
                    )

        if immediate_clear_id is not None and sent_message_id is not None:
            _execute_immediate_clear(
                session_factory,
                client=client,
                clear_outbox_id=immediate_clear_id,
                chat_id=job.chat_id,
                message_id=sent_message_id,
                now_fn=now_fn,
            )

    return summary


def cleanup_expired_bot_data(
    session_factory: sessionmaker[Session],
    *,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict[str, int]:
    now = now_fn()
    with session_factory() as session, session.begin():
        return bot_repo.cleanup_bot_tables(session, now=now)


def build_enabled_clients(settings: Settings) -> dict[str, BotDeliveryClient]:
    """Instantiate configured platform clients for enabled bots."""
    clients: dict[str, BotDeliveryClient] = {}
    if settings.telegram_bot_enabled and settings.telegram_bot_token is not None:
        clients["telegram"] = TelegramBotClient.from_settings(settings)
    if settings.bale_bot_enabled and settings.bale_bot_token is not None:
        clients["bale"] = BaleBotClient.from_settings(settings)
    return clients


def close_clients(clients: Mapping[str, BotDeliveryClient]) -> None:
    for client in clients.values():
        closer = getattr(client, "close", None)
        if callable(closer):
            closer()


def dispatch_for_app(session_factory: sessionmaker[Session], settings: Settings) -> None:
    clients = build_enabled_clients(settings)
    if not clients:
        return
    try:
        dispatch_pending_outbox(session_factory, clients=clients, limit=20, recover_stuck=False)
    except Exception:
        logger.exception("Background bot outbox dispatch failed")
    finally:
        close_clients(clients)


def schedule_outbox_dispatch(background_tasks: BackgroundTasks, request: Request) -> None:
    settings: Settings = request.app.state.settings
    if not (settings.telegram_bot_enabled or settings.bale_bot_enabled):
        return
    background_tasks.add_task(dispatch_for_app, request.app.state.sessions, settings)
