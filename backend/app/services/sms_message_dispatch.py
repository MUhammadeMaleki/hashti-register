"""One-shot Kavenegar dispatch and bounded, read-only provider-status reconciliation."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.models import EventMessageDelivery
from app.services.event_message_dispatch import (
    _claim,
    _finish_job,
    _recover_stuck,
    _validate_job,
)
from app.services.kavenegar import (
    DELIVERED_STATUS,
    FAILED_STATUSES,
    PENDING_STATUSES,
    KavenegarClient,
    KavenegarError,
)

MESSAGE_ID_STATUS_WINDOW = timedelta(hours=48)
LOCAL_ID_STATUS_WINDOW = timedelta(hours=12)


def _outcome(provider_status: int) -> str:
    if provider_status == DELIVERED_STATUS:
        return "delivered"
    if provider_status in FAILED_STATUSES:
        return "failed"
    if provider_status in PENDING_STATUSES:
        return "sent"
    return "unknown"


def dispatch_sms_event_messages(
    session_factory: sessionmaker[Session], *, settings: Settings,
    client: KavenegarClient, limit: int = 20, recover_stuck: bool = True,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict[str, int]:
    if not 1 <= limit <= 100:
        raise ValueError("limit_out_of_range")
    if not settings.kavenegar_enabled:
        raise ValueError("kavenegar_not_enabled")
    summary = {"recovered": 0, "claimed": 0, "sent": 0, "delivered": 0,
               "failed": 0, "unknown": 0, "stale": 0}
    with session_factory() as session, session.begin():
        if recover_stuck:
            summary["recovered"] = _recover_stuck(
                session, now=now_fn(), channels=("sms",),
            )
        jobs = _claim(session, limit=limit, now=now_fn(), channels=("sms",))
        summary["claimed"] = len(jobs)

    for job in jobs:
        with session_factory() as session, session.begin():
            valid = _validate_job(session, job, settings, now_fn())
        if not valid:
            summary["stale"] += 1
            continue

        try:
            # localid is the durable delivery ID; no DB transaction spans this POST.
            response = client.send_sms(
                local_id=job.delivery_id, receptor=job.destination, message=job.body_text,
            )
            status = _outcome(response.provider_status)
            provider_status = str(response.provider_status)
            message_id = response.message_id
            error_code = (
                f"sms_status_{response.provider_status}" if status == "failed" else None
            )
        except KavenegarError as error:
            status = "unknown" if error.uncertain else "failed"
            error_code = error.code
            provider_status = None
            message_id = None
        except ValueError:
            status, error_code, provider_status, message_id = (
                "failed", "sms_invalid_request", None, None,
            )
        except Exception:
            status, error_code, provider_status, message_id = (
                "unknown", "sms_network_unknown", None, None,
            )
        with session_factory() as session, session.begin():
            completed = _finish_job(
                session, job, status=status, now=now_fn(), error_code=error_code,
                provider_message_id=message_id, provider_status=provider_status,
            )
        if completed:
            summary[status] += 1
    return summary


def reconcile_sms_statuses(
    session_factory: sessionmaker[Session], *, client: KavenegarClient,
    limit: int = 20,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict[str, int]:
    """Never send in this flow; unknown initial results are queried by localid."""
    if not 1 <= limit <= 100:
        raise ValueError("limit_out_of_range")
    now = now_fn()
    eligible = or_(
        and_(
            EventMessageDelivery.provider_message_id.is_not(None),
            func.coalesce(
                EventMessageDelivery.sent_at, EventMessageDelivery.updated_at,
            ) > now - MESSAGE_ID_STATUS_WINDOW,
        ),
        and_(
            EventMessageDelivery.provider_message_id.is_(None),
            EventMessageDelivery.updated_at > now - LOCAL_ID_STATUS_WINDOW,
        ),
    )
    base = (
        EventMessageDelivery.channel == "sms",
        EventMessageDelivery.status.in_(("sent", "unknown")),
    )
    with session_factory() as session:
        expired = session.scalar(select(func.count()).select_from(EventMessageDelivery).where(
            *base, ~eligible,
        )) or 0
        rows = session.execute(select(
            EventMessageDelivery.id,
            EventMessageDelivery.status,
            EventMessageDelivery.provider_message_id,
            EventMessageDelivery.sent_at,
            EventMessageDelivery.updated_at,
        ).where(*base, eligible).order_by(EventMessageDelivery.id).limit(limit)).all()
    summary = {"checked": 0, "delivered": 0, "failed": 0,
               "sent": 0, "unchanged": 0, "errors": 0, "expired": expired}
    for row in rows:
        has_message_id = row.provider_message_id is not None
        try:
            response = client.get_status(**(
                {"message_id": row.provider_message_id} if has_message_id
                else {"local_id": row.id}
            ))
        except Exception:
            summary["errors"] += 1
            continue
        summary["checked"] += 1
        status = _outcome(response.provider_status)
        # 100 (invalid/expired) and unfamiliar codes cannot prove non-delivery.
        if status == "unknown":
            summary["unchanged"] += 1
            continue
        with session_factory() as session, session.begin():
            delivery = session.scalar(select(EventMessageDelivery).where(
                EventMessageDelivery.id == row.id,
            ).with_for_update())
            if delivery is None or delivery.status not in {"sent", "unknown"}:
                summary["unchanged"] += 1
                continue
            if delivery.provider_message_id != row.provider_message_id:
                summary["unchanged"] += 1
                continue
            if response.message_id is not None:
                delivery.provider_message_id = response.message_id
            delivery.provider_status = str(response.provider_status)
            delivery.updated_at = now_fn()
            if status == "delivered":
                delivery.status = "delivered"
                delivery.sent_at = delivery.sent_at or now
                delivery.delivered_at = now
                delivery.last_error = None
            elif status == "failed":
                delivery.status = "failed"
                delivery.last_error = f"sms_status_{response.provider_status}"
            else:
                delivery.status = "sent"
                delivery.sent_at = delivery.sent_at or now
                delivery.last_error = None
            summary[status] += 1
    return summary
