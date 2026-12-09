"""One-shot, at-most-once bot delivery for confirmed event messages."""

import html
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.bot.clients.base import BotDeliveryClient, BotDeliveryError
from app.core.config import Settings
from app.models import Event, EventMessageAttempt, EventMessageBatch, EventMessageDelivery
from app.services.event_messages import _check_draft

STUCK_PROCESSING_AGE = timedelta(minutes=15)
_BOLD_SPAN = re.compile(r"\*\*([^*\n]+)\*\*")


def _format_bot_message(text: str) -> tuple[str, str | None]:
    """Render simple bold spans safely for Telegram HTML and Bale's HTML adapter."""
    if not _BOLD_SPAN.search(text):
        return text, None
    parts = _BOLD_SPAN.split(text)
    return "".join(
        f"<b>{html.escape(part)}</b>" if index % 2 else html.escape(part)
        for index, part in enumerate(parts)
    ), "HTML"


@dataclass(frozen=True)
class MessageJob:
    delivery_id: int
    attempt_id: int
    channel: str
    destination: str
    body_text: str
    registration_id: int | None = None


def _finish_locked(
    delivery: EventMessageDelivery, attempt: EventMessageAttempt, *,
    status: str, now: datetime, error_code: str | None = None,
    provider_message_id: str | None = None,
) -> None:
    delivery.status = status
    delivery.updated_at = now
    delivery.last_error = error_code
    delivery.provider_message_id = provider_message_id
    if status in {"sent", "delivered"}:
        delivery.sent_at = now
    if status == "delivered":
        delivery.delivered_at = now
    attempt.outcome = status
    attempt.finished_at = now
    attempt.error_code = error_code
    attempt.provider_message_id = provider_message_id


def _recover_stuck(
    session: Session, *, now: datetime, channels: tuple[str, ...] = ("telegram", "bale"),
) -> int:
    rows = session.scalars(
        select(EventMessageDelivery).where(
            EventMessageDelivery.status == "processing",
            EventMessageDelivery.channel.in_(channels),
            EventMessageDelivery.updated_at < now - STUCK_PROCESSING_AGE,
        ).order_by(EventMessageDelivery.id).limit(100).with_for_update(skip_locked=True)
    ).all()
    for row in rows:
        attempt = session.scalar(select(EventMessageAttempt).where(
            EventMessageAttempt.delivery_id == row.id,
            EventMessageAttempt.attempt_number == row.attempt_count,
        ).with_for_update())
        if attempt is not None:
            _finish_locked(row, attempt, status="unknown", now=now,
                           error_code="worker_interrupted")
        else:
            row.status = "unknown"
            row.last_error = "worker_interrupted"
            row.updated_at = now
    return len(rows)


def _claim(
    session: Session, *, limit: int, now: datetime,
    channels: tuple[str, ...] = ("telegram", "bale"),
) -> list[MessageJob]:
    rows = session.scalars(
        select(EventMessageDelivery).where(
            EventMessageDelivery.status == "queued",
            EventMessageDelivery.channel.in_(channels),
        ).order_by(EventMessageDelivery.id).limit(limit).with_for_update(skip_locked=True)
    ).all()
    jobs = []
    for row in rows:
        row.status = "processing"
        row.attempt_count += 1
        row.updated_at = now
        attempt = EventMessageAttempt(
            delivery_id=row.id, attempt_number=row.attempt_count,
            outcome="processing", started_at=now,
        )
        session.add(attempt)
        session.flush()
        jobs.append(MessageJob(
            delivery_id=row.id, attempt_id=attempt.id, channel=row.channel,
            destination=row.destination_snapshot, body_text=row.body_text,
            registration_id=row.registration_id if row.kind in {"bill", "combined"} else None,
        ))
    return jobs


def _validate_job(session: Session, job: MessageJob, settings: Settings, now: datetime) -> bool:
    row = session.scalar(select(EventMessageDelivery).where(
        EventMessageDelivery.id == job.delivery_id,
    ).with_for_update())
    if row is None or row.status != "processing":
        return False
    attempt = session.get(EventMessageAttempt, job.attempt_id)
    batch = session.get(EventMessageBatch, row.batch_id)
    event = session.scalar(select(Event).where(Event.id == batch.event_id).with_for_update())
    try:
        if batch.status != "queued" or event is None:
            raise ValueError("batch_changed")
        snapshot = _check_draft(
            session, batch=batch, event=event, settings=settings,
            only_registration_id=row.registration_id, only_channel=row.channel,
        )[0]
        if any((
            snapshot["guest_id"] != row.guest_id,
            snapshot["bot_link_id"] != row.bot_link_id,
            snapshot["kind"] != row.kind,
            snapshot["channel"] != row.channel,
            snapshot["destination_snapshot"] != row.destination_snapshot,
            snapshot["body_text"] != row.body_text,
            snapshot["finance_snapshot_json"] != row.finance_snapshot_json,
            snapshot["survey_url_snapshot"] != row.survey_url_snapshot,
            row.channel != job.channel,
            row.destination_snapshot != job.destination,
            row.body_text != job.body_text,
        )) or not job.destination.lstrip("-").isdigit():
            raise ValueError("delivery_changed")
    except (HTTPException, KeyError, TypeError, ValueError):
        _finish_locked(row, attempt, status="stale", now=now, error_code="preview_stale")
        return False
    return True


def _finish_job(
    session: Session, job: MessageJob, *, status: str, now: datetime,
    error_code: str | None = None, provider_message_id: str | None = None,
    provider_status: str | None = None,
) -> bool:
    row = session.scalar(select(EventMessageDelivery).where(
        EventMessageDelivery.id == job.delivery_id,
    ).with_for_update())
    if row is None or row.status != "processing":
        return False
    attempt = session.get(EventMessageAttempt, job.attempt_id)
    _finish_locked(row, attempt, status=status, now=now, error_code=error_code,
                   provider_message_id=provider_message_id)
    row.provider_status = provider_status
    return True


def dispatch_bot_event_messages(
    session_factory: sessionmaker[Session], *, settings: Settings,
    clients: Mapping[str, BotDeliveryClient], limit: int = 20,
    recover_stuck: bool = True,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict[str, int]:
    """Claim bot rows only; never retry a result that might have reached a provider."""
    if not 1 <= limit <= 100:
        raise ValueError("limit_out_of_range")
    result = {"recovered": 0, "claimed": 0, "sent": 0, "failed": 0,
              "unknown": 0, "stale": 0}
    with session_factory() as session, session.begin():
        if recover_stuck:
            result["recovered"] = _recover_stuck(session, now=now_fn())
        jobs = _claim(session, limit=limit, now=now_fn())
        result["claimed"] = len(jobs)

    for job in jobs:
        with session_factory() as session, session.begin():
            valid = _validate_job(session, job, settings, now_fn())
        if not valid:
            result["stale"] += 1
            continue

        client = clients.get(job.channel)
        if client is None:
            status, code, message_id = "failed", "client_unavailable", None
        else:
            # No database transaction is open during the external HTTP call.
            try:
                outgoing_text, parse_mode = _format_bot_message(job.body_text)
                sent_id = client.send_message(
                    int(job.destination), outgoing_text, parse_mode=parse_mode,
                    **({"reply_markup": {"inline_keyboard": [[{
                        "text": "💳 پرداخت این هشتی",
                        "callback_data": f"st:show:{job.registration_id}",
                    }]]}} if job.registration_id is not None else {}),
                )
                if not isinstance(sent_id, int) or isinstance(sent_id, bool) or sent_id <= 0:
                    raise BotDeliveryError("missing_message_id", permanent=False)
                message_id = str(sent_id)
                status, code = "sent", None
            except BotDeliveryError as error:
                status = "failed" if error.permanent else "unknown"
                code = (
                    f"bot_api_{error.status_code}"
                    if error.status_code is not None else "bot_delivery_error"
                )
                message_id = None
            except Exception:
                status, code, message_id = "unknown", "network_unknown", None
        with session_factory() as session, session.begin():
            completed = _finish_job(
                session, job, status=status, now=now_fn(), error_code=code,
                provider_message_id=message_id,
            )
        if completed:
            result[status] += 1
    return result


def event_message_queue_health(session: Session) -> dict:
    statuses = {"queued": 0, "processing": 0, "sent": 0, "delivered": 0,
                "failed": 0, "unknown": 0, "stale": 0}
    for status, count in session.execute(
        select(EventMessageDelivery.status, func.count()).group_by(EventMessageDelivery.status)
    ):
        statuses[status] = count
    oldest = session.scalar(select(func.min(EventMessageDelivery.created_at)).where(
        EventMessageDelivery.status == "queued"
    ))
    return {"counts": statuses, "oldest_queued_at": oldest.astimezone(UTC).isoformat()
            if oldest is not None else None}
