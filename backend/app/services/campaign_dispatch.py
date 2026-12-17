"""At-most-once campaign delivery for Telegram, Bale (file_id cache & 429 retry), and SMS."""

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.bot.clients.base import BotDeliveryClient, BotDeliveryError
from app.core.config import Settings
from app.models import BotLink, Campaign, CampaignAttempt, CampaignDelivery, Event
from app.services.campaigns import poster_file_path
from app.services.event_message_dispatch import STUCK_PROCESSING_AGE, _format_bot_message
from app.services.kavenegar import (
    DELIVERED_STATUS,
    FAILED_STATUSES,
    PENDING_STATUSES,
    KavenegarClient,
    KavenegarError,
)
from app.services.sms_message_dispatch import LOCAL_ID_STATUS_WINDOW, MESSAGE_ID_STATUS_WINDOW

MAX_RATE_LIMIT_RETRIES = 3
DEFAULT_THROTTLE_SECONDS = {"telegram": 0.05, "bale": 0.15}


@dataclass(frozen=True)
class CampaignJob:
    delivery_id: int
    attempt_id: int
    campaign_id: int
    channel: str
    destination: str
    body_text: str
    sms_local_id: int | None
    kind: str
    target_event_id: int | None
    include_poster: bool
    include_register_buttons: bool
    cached_file_id: str | None
    poster_path_str: str | None


def _sms_outcome(provider_status: int) -> str:
    if provider_status == DELIVERED_STATUS:
        return "delivered"
    if provider_status in FAILED_STATUSES:
        return "failed"
    if provider_status in PENDING_STATUSES:
        return "sent"
    return "unknown"


def campaign_invite_keyboard(campaign_id: int, event_id: int) -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": "👤 ثبت‌نام خودم", "callback_data": f"cp:s:{campaign_id}:{event_id}"},
                {"text": "👥 خودم و همراهانم", "callback_data": f"cp:g:{campaign_id}:{event_id}"},
            ],
        ]
    }


def _finish_locked(
    delivery: CampaignDelivery,
    attempt: CampaignAttempt | None,
    *,
    status: str,
    now: datetime,
    error_code: str | None = None,
    failure_kind: str | None = None,
    provider_message_id: str | None = None,
    provider_status: str | None = None,
) -> None:
    delivery.status = status
    delivery.updated_at = now
    delivery.last_error = error_code
    delivery.failure_kind = failure_kind if status == "failed" else None
    delivery.provider_message_id = provider_message_id
    delivery.provider_status = provider_status
    if status in {"sent", "delivered"}:
        delivery.sent_at = now
    if status == "delivered":
        delivery.delivered_at = now
    if attempt is not None:
        attempt.outcome = status
        attempt.finished_at = now
        attempt.error_code = error_code
        attempt.provider_message_id = provider_message_id


def _recover_stuck_campaigns(
    session: Session, *, now: datetime, channels: tuple[str, ...]
) -> int:
    rows = session.scalars(
        select(CampaignDelivery)
        .where(
            CampaignDelivery.status == "processing",
            CampaignDelivery.channel.in_(channels),
            CampaignDelivery.updated_at < now - STUCK_PROCESSING_AGE,
        )
        .order_by(CampaignDelivery.id)
        .limit(100)
        .with_for_update(skip_locked=True)
    ).all()
    for row in rows:
        attempt = session.scalar(
            select(CampaignAttempt)
            .where(
                CampaignAttempt.delivery_id == row.id,
                CampaignAttempt.attempt_number == row.attempt_count,
            )
            .with_for_update()
        )
        _finish_locked(
            row, attempt, status="unknown", now=now, error_code="worker_interrupted"
        )
    return len(rows)


def _claim_campaigns(
    session: Session, *, limit: int, now: datetime, channels: tuple[str, ...]
) -> list[CampaignJob]:
    rows = session.scalars(
        select(CampaignDelivery)
        .where(
            CampaignDelivery.status == "queued",
            CampaignDelivery.channel.in_(channels),
            or_(
                CampaignDelivery.next_retry_at.is_(None),
                CampaignDelivery.next_retry_at <= now,
            ),
        )
        .order_by(CampaignDelivery.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    jobs: list[CampaignJob] = []
    for row in rows:
        campaign = session.get(Campaign, row.campaign_id)
        event = (
            session.get(Event, campaign.target_event_id)
            if (campaign is not None and campaign.target_event_id is not None)
            else None
        )
        trigger = (
            "initial"
            if row.attempt_count == 0
            else ("rate_limit" if row.auto_retry_count > 0 else "manual_retry")
        )
        row.status = "processing"
        row.attempt_count += 1
        row.next_retry_at = None
        row.updated_at = now
        attempt = CampaignAttempt(
            delivery_id=row.id,
            attempt_number=row.attempt_count,
            trigger=trigger,
            sms_local_id=row.sms_local_id,
            outcome="processing",
            started_at=now,
        )
        session.add(attempt)
        session.flush()
        cached_file_id = None
        if campaign is not None:
            cached_file_id = (
                campaign.telegram_file_id
                if row.channel == "telegram"
                else (campaign.bale_file_id if row.channel == "bale" else None)
            )
        poster = (
            poster_file_path(event)
            if (event is not None and campaign and campaign.include_poster)
            else None
        )
        jobs.append(
            CampaignJob(
                delivery_id=row.id,
                attempt_id=attempt.id,
                campaign_id=row.campaign_id,
                channel=row.channel,
                destination=row.destination_snapshot,
                body_text=row.body_text,
                sms_local_id=row.sms_local_id,
                kind=campaign.kind if campaign else "general",
                target_event_id=campaign.target_event_id if campaign else None,
                include_poster=bool(campaign.include_poster) if campaign else False,
                include_register_buttons=(
                    bool(campaign.include_register_buttons) if campaign else False
                ),
                cached_file_id=cached_file_id,
                poster_path_str=str(poster) if poster is not None else None,
            )
        )
    return jobs


def _validate_campaign_job(
    session: Session, job: CampaignJob, settings: Settings, now: datetime
) -> tuple[bool, str | None]:
    row = session.scalar(
        select(CampaignDelivery).where(CampaignDelivery.id == job.delivery_id).with_for_update()
    )
    if row is None or row.status != "processing":
        return False, None
    attempt = session.get(CampaignAttempt, job.attempt_id)
    campaign = session.get(Campaign, row.campaign_id)
    if campaign is None or campaign.status != "queued":
        _finish_locked(row, attempt, status="stale", now=now, error_code="campaign_not_active")
        return False, None
    event = (
        session.get(Event, campaign.target_event_id)
        if campaign.target_event_id is not None
        else None
    )
    if campaign.kind == "event_invite":
        if event is None or event.is_cancelled:
            _finish_locked(row, attempt, status="stale", now=now, error_code="event_cancelled")
            return False, None
        if campaign.include_poster and poster_file_path(event) is None:
            _finish_locked(row, attempt, status="stale", now=now, error_code="event_poster_missing")
            return False, None
    if row.channel in {"telegram", "bale"}:
        if row.channel == "telegram" and not settings.telegram_bot_enabled:
            _finish_locked(row, attempt, status="stale", now=now, error_code="channel_disabled")
            return False, None
        if row.channel == "bale" and not settings.bale_bot_enabled:
            _finish_locked(row, attempt, status="stale", now=now, error_code="channel_disabled")
            return False, None
        link = session.get(BotLink, row.bot_link_id) if row.bot_link_id else None
        if (
            link is None
            or link.revoked_at is not None
            or link.actor_type != "guest"
            or link.guest_id != row.guest_id
            or link.platform != row.channel
            or str(link.platform_chat_id) != row.destination_snapshot
            or not row.destination_snapshot.lstrip("-").isdigit()
        ):
            _finish_locked(row, attempt, status="stale", now=now, error_code="bot_link_changed")
            return False, None
        fresh_file_id = (
            campaign.telegram_file_id if row.channel == "telegram" else campaign.bale_file_id
        )
        return True, fresh_file_id
    if not settings.kavenegar_enabled or row.sms_local_id is None:
        _finish_locked(row, attempt, status="stale", now=now, error_code="channel_disabled")
        return False, None
    return True, None


def _requeue_rate_limited(
    session: Session, job: CampaignJob, *, retry_after_seconds: int, now: datetime
) -> bool:
    row = session.scalar(
        select(CampaignDelivery).where(CampaignDelivery.id == job.delivery_id).with_for_update()
    )
    if row is None or row.status != "processing":
        return False
    attempt = session.get(CampaignAttempt, job.attempt_id)
    if row.auto_retry_count >= MAX_RATE_LIMIT_RETRIES:
        _finish_locked(
            row,
            attempt,
            status="failed",
            failure_kind="retryable",
            now=now,
            error_code="bot_api_429",
        )
        return False
    row.status = "queued"
    row.auto_retry_count += 1
    row.next_retry_at = now + timedelta(seconds=max(1, min(retry_after_seconds, 120)))
    row.last_error = "bot_api_429"
    row.updated_at = now
    if attempt is not None:
        attempt.outcome = "failed"
        attempt.finished_at = now
        attempt.error_code = "bot_api_429"
    return True


def _cache_campaign_file_id(
    session: Session, *, campaign_id: int, channel: str, file_id: str | None
) -> None:
    if not file_id:
        return
    campaign = session.scalar(
        select(Campaign).where(Campaign.id == campaign_id).with_for_update()
    )
    if campaign is None:
        return
    if channel == "telegram" and not campaign.telegram_file_id:
        campaign.telegram_file_id = file_id
    elif channel == "bale" and not campaign.bale_file_id:
        campaign.bale_file_id = file_id


def _send_bot_campaign_payload(
    client: BotDeliveryClient,
    *,
    job: CampaignJob,
    cached_file_id: str | None,
    poster_bytes: bytes | None,
) -> tuple[int, str | None]:
    outgoing_text, parse_mode = _format_bot_message(job.body_text)
    reply_markup = (
        campaign_invite_keyboard(job.campaign_id, job.target_event_id)
        if (
            job.kind == "event_invite"
            and job.include_register_buttons
            and job.target_event_id is not None
        )
        else None
    )
    chat_id = int(job.destination)
    if job.include_poster and poster_bytes is not None:
        send_with_fid = getattr(client, "send_photo_with_file_id", None)
        if callable(send_with_fid):
            if cached_file_id:
                try:
                    return send_with_fid(
                        chat_id,
                        photo_file_id=cached_file_id,
                        caption=outgoing_text,
                        reply_markup=reply_markup,
                        parse_mode=parse_mode,
                    )
                except BotDeliveryError as err:
                    if err.status_code != 400:
                        raise
            return send_with_fid(
                chat_id,
                photo=poster_bytes,
                filename="poster.jpg",
                caption=outgoing_text,
                reply_markup=reply_markup,
                parse_mode=parse_mode,
            )
        sent_id = client.send_photo(
            chat_id,
            poster_bytes,
            filename="poster.jpg",
            caption=outgoing_text,
            reply_markup=reply_markup,
            parse_mode=parse_mode,
        )
        return sent_id, None

    sent_id = client.send_message(
        chat_id,
        outgoing_text,
        reply_markup=reply_markup,
        parse_mode=parse_mode,
    )
    return sent_id, None


def dispatch_bot_campaign_messages(
    session_factory: sessionmaker[Session],
    *,
    settings: Settings,
    clients: Mapping[str, BotDeliveryClient],
    limit: int = 20,
    recover_stuck: bool = True,
    sleep_fn: Callable[[float], None] = time.sleep,
    throttle_seconds: Mapping[str, float] = DEFAULT_THROTTLE_SECONDS,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict[str, int]:
    if not 1 <= limit <= 100:
        raise ValueError("limit_out_of_range")
    result = {
        "recovered": 0,
        "claimed": 0,
        "sent": 0,
        "failed": 0,
        "unknown": 0,
        "stale": 0,
        "requeued": 0,
    }
    with session_factory() as session, session.begin():
        if recover_stuck:
            result["recovered"] = _recover_stuck_campaigns(
                session, now=now_fn(), channels=("telegram", "bale")
            )
        jobs = _claim_campaigns(session, limit=limit, now=now_fn(), channels=("telegram", "bale"))
        result["claimed"] = len(jobs)

    poster_cache: dict[str, bytes] = {}
    file_id_memory: dict[tuple[int, str], str] = {}

    for index, job in enumerate(jobs):
        with session_factory() as session, session.begin():
            valid, db_file_id = _validate_campaign_job(session, job, settings, now_fn())
        if not valid:
            result["stale"] += 1
            continue

        cached_fid = (
            file_id_memory.get((job.campaign_id, job.channel))
            or db_file_id
            or job.cached_file_id
        )
        poster_bytes = None
        if job.include_poster and job.poster_path_str:
            if job.poster_path_str not in poster_cache:
                try:
                    with open(job.poster_path_str, "rb") as fh:
                        poster_cache[job.poster_path_str] = fh.read()
                except OSError:
                    poster_bytes = None
            poster_bytes = poster_cache.get(job.poster_path_str)

        client = clients.get(job.channel)
        if client is None:
            status, code, failure_kind, message_id, new_fid = (
                "failed",
                "client_unavailable",
                "retryable",
                None,
                None,
            )
            rate_limited_after = None
        else:
            rate_limited_after = None
            new_fid = None
            try:
                sent_id, new_fid = _send_bot_campaign_payload(
                    client,
                    job=job,
                    cached_file_id=cached_fid,
                    poster_bytes=poster_bytes,
                )
                if not isinstance(sent_id, int) or isinstance(sent_id, bool) or sent_id <= 0:
                    raise BotDeliveryError("missing_message_id", permanent=False)
                status, code, failure_kind, message_id = "sent", None, None, str(sent_id)
            except BotDeliveryError as error:
                if error.status_code == 429:
                    rate_limited_after = error.retry_after_seconds or 5
                    status, code, failure_kind, message_id = (
                        "failed",
                        "bot_api_429",
                        "retryable",
                        None,
                    )
                elif error.permanent:
                    status = "failed"
                    code = (
                        f"bot_api_{error.status_code}"
                        if error.status_code is not None
                        else "bot_delivery_error"
                    )
                    failure_kind = (
                        "permanent" if error.status_code in {400, 403} else "retryable"
                    )
                    message_id = None
                else:
                    status = "unknown"
                    code = (
                        f"bot_api_{error.status_code}"
                        if error.status_code is not None
                        else "bot_delivery_error"
                    )
                    failure_kind = None
                    message_id = None
            except Exception:
                status, code, failure_kind, message_id = (
                    "unknown",
                    "network_unknown",
                    None,
                    None,
                )

        if rate_limited_after is not None:
            with session_factory() as session, session.begin():
                requeued = _requeue_rate_limited(
                    session, job, retry_after_seconds=rate_limited_after, now=now_fn()
                )
            if requeued:
                result["requeued"] += 1
            else:
                result["failed"] += 1
        else:
            with session_factory() as session, session.begin():
                row = session.scalar(
                    select(CampaignDelivery)
                    .where(CampaignDelivery.id == job.delivery_id)
                    .with_for_update()
                )
                if row is not None and row.status == "processing":
                    attempt = session.get(CampaignAttempt, job.attempt_id)
                    _finish_locked(
                        row,
                        attempt,
                        status=status,
                        now=now_fn(),
                        error_code=code,
                        failure_kind=failure_kind,
                        provider_message_id=message_id,
                    )
                    if status == "sent" and new_fid:
                        file_id_memory[(job.campaign_id, job.channel)] = new_fid
                        _cache_campaign_file_id(
                            session,
                            campaign_id=job.campaign_id,
                            channel=job.channel,
                            file_id=new_fid,
                        )
                    result[status] += 1

        delay = throttle_seconds.get(job.channel, 0.0)
        if delay > 0 and index + 1 < len(jobs):
            sleep_fn(delay)

    return result


def dispatch_sms_campaign_messages(
    session_factory: sessionmaker[Session],
    *,
    settings: Settings,
    client: KavenegarClient,
    limit: int = 20,
    recover_stuck: bool = True,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict[str, int]:
    if not 1 <= limit <= 100:
        raise ValueError("limit_out_of_range")
    if not settings.kavenegar_enabled:
        raise ValueError("kavenegar_not_enabled")
    summary = {
        "recovered": 0,
        "claimed": 0,
        "sent": 0,
        "delivered": 0,
        "failed": 0,
        "unknown": 0,
        "stale": 0,
    }
    with session_factory() as session, session.begin():
        if recover_stuck:
            summary["recovered"] = _recover_stuck_campaigns(
                session, now=now_fn(), channels=("sms",)
            )
        jobs = _claim_campaigns(session, limit=limit, now=now_fn(), channels=("sms",))
        summary["claimed"] = len(jobs)

    for job in jobs:
        with session_factory() as session, session.begin():
            valid, _ = _validate_campaign_job(session, job, settings, now_fn())
        if not valid:
            summary["stale"] += 1
            continue

        assert job.sms_local_id is not None
        try:
            response = client.send_sms(
                local_id=job.sms_local_id,
                receptor=job.destination,
                message=job.body_text,
            )
            status = _sms_outcome(response.provider_status)
            provider_status = str(response.provider_status)
            message_id = response.message_id
            error_code = (
                f"sms_status_{response.provider_status}" if status == "failed" else None
            )
            failure_kind = (
                "permanent"
                if (status == "failed" and response.provider_status in {11, 14})
                else ("retryable" if status == "failed" else None)
            )
        except KavenegarError as error:
            status = "unknown" if error.uncertain else "failed"
            error_code = error.code
            failure_kind = "retryable" if status == "failed" else None
            provider_status = None
            message_id = None
        except ValueError:
            status, error_code, failure_kind, provider_status, message_id = (
                "failed",
                "sms_invalid_request",
                "permanent",
                None,
                None,
            )
        except Exception:
            status, error_code, failure_kind, provider_status, message_id = (
                "unknown",
                "sms_network_unknown",
                None,
                None,
                None,
            )
        with session_factory() as session, session.begin():
            row = session.scalar(
                select(CampaignDelivery)
                .where(CampaignDelivery.id == job.delivery_id)
                .with_for_update()
            )
            if row is not None and row.status == "processing":
                attempt = session.get(CampaignAttempt, job.attempt_id)
                _finish_locked(
                    row,
                    attempt,
                    status=status,
                    now=now_fn(),
                    error_code=error_code,
                    failure_kind=failure_kind,
                    provider_message_id=message_id,
                    provider_status=provider_status,
                )
                summary[status] += 1
    return summary


def reconcile_campaign_sms_statuses(
    session_factory: sessionmaker[Session],
    *,
    client: KavenegarClient,
    limit: int = 20,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict[str, int]:
    if not 1 <= limit <= 100:
        raise ValueError("limit_out_of_range")
    now = now_fn()
    eligible = or_(
        and_(
            CampaignDelivery.provider_message_id.is_not(None),
            func.coalesce(CampaignDelivery.sent_at, CampaignDelivery.updated_at)
            > now - MESSAGE_ID_STATUS_WINDOW,
        ),
        and_(
            CampaignDelivery.provider_message_id.is_(None),
            CampaignDelivery.sms_local_id.is_not(None),
            CampaignDelivery.updated_at > now - LOCAL_ID_STATUS_WINDOW,
        ),
    )
    base = (
        CampaignDelivery.channel == "sms",
        CampaignDelivery.status.in_(("sent", "unknown")),
    )
    with session_factory() as session:
        expired = (
            session.scalar(
                select(func.count()).select_from(CampaignDelivery).where(*base, ~eligible)
            )
            or 0
        )
        rows = session.execute(
            select(
                CampaignDelivery.id,
                CampaignDelivery.status,
                CampaignDelivery.provider_message_id,
                CampaignDelivery.sms_local_id,
            )
            .where(*base, eligible)
            .order_by(CampaignDelivery.id)
            .limit(limit)
        ).all()

    summary = {
        "checked": 0,
        "delivered": 0,
        "failed": 0,
        "sent": 0,
        "unchanged": 0,
        "errors": 0,
        "expired": int(expired),
    }
    for row in rows:
        try:
            response = client.get_status(
                **(
                    {"message_id": row.provider_message_id}
                    if row.provider_message_id is not None
                    else {"local_id": row.sms_local_id}
                )
            )
        except Exception:
            summary["errors"] += 1
            continue
        summary["checked"] += 1
        status = _sms_outcome(response.provider_status)
        if status == "unknown":
            summary["unchanged"] += 1
            continue
        with session_factory() as session, session.begin():
            delivery = session.scalar(
                select(CampaignDelivery).where(CampaignDelivery.id == row.id).with_for_update()
            )
            if delivery is None or delivery.status not in {"sent", "unknown"}:
                summary["unchanged"] += 1
                continue
            delivery.provider_status = str(response.provider_status)
            if response.message_id and not delivery.provider_message_id:
                delivery.provider_message_id = response.message_id
            if status == delivery.status:
                summary["unchanged"] += 1
                continue
            ts = now_fn()
            delivery.status = status
            delivery.updated_at = ts
            if status == "delivered":
                delivery.delivered_at = ts
                if delivery.sent_at is None:
                    delivery.sent_at = ts
                delivery.last_error = None
                delivery.failure_kind = None
            elif status == "failed":
                delivery.last_error = f"sms_status_{response.provider_status}"
                delivery.failure_kind = (
                    "permanent" if response.provider_status in {11, 14} else "retryable"
                )
            elif status == "sent" and delivery.sent_at is None:
                delivery.sent_at = ts
            summary[status] += 1
    return summary
