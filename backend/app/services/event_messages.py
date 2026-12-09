"""Survey links, message previews, durable queueing, and delivery history."""

import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import (
    Event,
    EventMessageAttempt,
    EventMessageBatch,
    EventMessageDelivery,
    Registration,
)
from app.repositories import events as events_repo
from app.repositories import financial_registrations as financial_repo
from app.schemas.event_messages import (
    MessagePreviewRequest,
    MessageTemplates,
    MessageText,
    SurveyLinkPatch,
)
from app.services.auth import Actor
from app.services.finance import finance_state_from_totals
from app.services.locations import log_change


def update_survey_link(
    session: Session, *, event_id: int, body: SurveyLinkPatch, actor: Actor
) -> dict:
    with session.begin():
        event = events_repo.event_for_update(session, event_id)
        if event is None:
            raise HTTPException(status_code=404, detail="event_not_found")
        if event.is_cancelled:
            raise HTTPException(status_code=409, detail="event_cancelled")
        old_url = event.survey_url
        event.survey_url = body.survey_url
        if old_url != body.survey_url:
            log_change(
                session,
                actor=actor,
                action="event.survey_link_updated",
                entity_type="event",
                entity_id=event_id,
                before={"survey_url": old_url},
                after={"survey_url": body.survey_url},
            )
    return {"survey_url": body.survey_url}


def message_options(
    session: Session, *, event_id: int, registration_ids: list[int], settings: Settings
) -> dict:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="event_not_found")
    if len(set(registration_ids)) != len(registration_ids):
        raise HTTPException(status_code=422, detail="duplicate_registration_id")
    rows = financial_repo.message_option_rows(session, event_id, registration_ids)
    by_id = {row.id: row for row in rows}
    if len(by_id) != len(registration_ids):
        raise HTTPException(status_code=404, detail="registration_not_found")
    links = financial_repo.active_guest_bot_links(session, [row.guest_id for row in rows])
    survey_url = event.survey_url if not event.is_cancelled else None
    items = [
        _options_for_row(by_id[registration_id], event, settings, links)
        for registration_id in registration_ids
    ]
    return {
        "survey_url": survey_url,
        "survey_domain": urlsplit(survey_url).hostname if survey_url else None,
        "items": items,
    }


def _options_for_row(row, event: Event, settings: Settings, links: dict) -> dict:
    sendable = not event.is_cancelled
    return {
        "registration_id": row.id,
        "bill_available": sendable,
        "survey_available": sendable and bool(event.survey_url)
        and row.attendance == "present",
        "channels": {
            "sms": sendable and settings.kavenegar_enabled
            and bool(re.fullmatch(r"09[0-9]{9}", row.phone)),
            "telegram": sendable and settings.telegram_bot_enabled
            and (row.guest_id, "telegram") in links,
            "bale": sendable and settings.bale_bot_enabled
            and (row.guest_id, "bale") in links,
        },
    }


_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

SHARED_MESSAGE_TEMPLATES = {
    "bill": (
        "سلام {نام}،\nصورتحساب **«{هشتی}»** آماده است.\n{خلاصه_مالی}\n"
        "مانده بدهی همین هشتی: {بدهی} تومان\nپرداخت و پیگیری: {لینک_پرداخت}"
    ),
    "survey": (
        "سلام {نام}،\nخوشحال می‌شویم نظرت را دربارهٔ {هشتی} بدانیم.\n"
        "لینک نظرسنجی: {لینک_نظرسنجی}"
    ),
    "combined": (
        "سلام {نام}،\nصورتحساب و نظرسنجی {هشتی} آماده است.\n{خلاصه_مالی}\n"
        "مانده بدهی همین هشتی: {بدهی} تومان\nپرداخت و پیگیری: {لینک_پرداخت}\n"
        "لینک نظرسنجی: {لینک_نظرسنجی}"
    ),
}


def _persian_number(value: int) -> str:
    return f"{value:,}".translate(_PERSIAN_DIGITS)


def _render_message(
    *, kind: str, channel: str, templates: MessageTemplates, event: Event,
    guest_name: str, finance: dict | None, followup_url: str,
) -> str:
    template = getattr(templates, kind)
    lines = [
        f"{template.greeting} {guest_name}،".strip(),
        template.introduction,
        *_required_message_lines(
            kind=kind, channel=channel, event=event, finance=finance,
            followup_url=followup_url,
        ),
    ]
    lines.append(template.closing)
    return "\n".join(line for line in lines if line)


def _required_message_lines(
    *, kind: str, channel: str, event: Event, finance: dict | None,
    followup_url: str,
) -> list[str]:
    lines = [f"هشتی شماره {_persian_number(event.event_number)}: {event.title}"]
    if kind in {"bill", "combined"}:
        if channel != "sms":
            lines.extend([
                f"جمع هزینه: {_persian_number(finance['charges'])} تومان",
                f"تخفیف: {_persian_number(finance['discounts'])} تومان",
                f"تسویه‌شده: {_persian_number(finance['settlements'])} تومان",
            ])
        lines.extend([
            f"مانده بدهی همین هشتی: {_persian_number(finance['debt'])} تومان",
            f"پرداخت و پیگیری: {followup_url}",
        ])
    if kind in {"survey", "combined"}:
        lines.append(f"لینک نظرسنجی: {event.survey_url}")
    return lines


def _render_shared_message(
    template_text: str, *, kind: str, channel: str, event: Event,
    guest_name: str, finance: dict | None, followup_url: str,
) -> str:
    text = template_text.replace("\r\n", "\n").strip()
    if not text or len(text) > 800:
        raise ValueError("message_template_length_invalid")
    required = {"{نام}", "{هشتی}"}
    if kind in {"bill", "combined"}:
        required.update({"{خلاصه_مالی}", "{بدهی}", "{لینک_پرداخت}"})
    if kind in {"survey", "combined"}:
        required.add("{لینک_نظرسنجی}")
    tokens = re.findall(r"\{[^{}]+\}", text)
    if set(tokens) != required or any(tokens.count(token) != 1 for token in required):
        raise ValueError("message_template_tokens_invalid")
    free_text = re.sub(r"\{[^{}]+\}", "", text)
    if "{" in free_text or "}" in free_text:
        raise ValueError("message_template_tokens_invalid")
    try:
        MessageText.general_text_only(free_text)
    except ValueError:
        raise ValueError("message_template_text_invalid") from None
    if kind == "survey":
        normalized = free_text.replace("ي", "ی").replace("ك", "ک")
        if re.search(r"بدهی|بدهکار|پرداخت|صورتحساب|تسویه|تومان|ریال|مانده|کیف پول", normalized):
            raise ValueError("survey_payment_claim")
    summary = "" if channel == "sms" or finance is None else "\n".join((
        f"جمع هزینه: {_persian_number(finance['charges'])} تومان",
        f"تخفیف: {_persian_number(finance['discounts'])} تومان",
        f"تسویه‌شده: {_persian_number(finance['settlements'])} تومان",
    ))
    values = {
        "{نام}": guest_name,
        "{هشتی}": f"هشتی شماره {_persian_number(event.event_number)}: {event.title}",
        "{خلاصه_مالی}": summary,
        "{بدهی}": _persian_number(finance["debt"]) if finance else "",
        "{لینک_پرداخت}": followup_url,
        "{لینک_نظرسنجی}": event.survey_url or "",
    }
    rendered = re.sub(r"\{[^{}]+\}", lambda match: values[match.group()], text)
    return "\n".join(line for line in rendered.splitlines() if line.strip())


def _render_editable_message(
    text: str, *, kind: str, channel: str, event: Event,
    guest_name: str, finance: dict | None, followup_url: str,
) -> str:
    """Render a single editable message; links and financial wording are staff-controlled."""
    text = text.replace("\r\n", "\n").strip()
    if not text or len(text) > 800 or any(ord(char) < 32 and char not in "\n\t" for char in text):
        raise ValueError("message_template_length_invalid")
    allowed = {"{نام}", "{هشتی}"}
    if kind == "bill":
        allowed.update({"{خلاصه_مالی}", "{بدهی}", "{لینک_پرداخت}"})
    tokens = re.findall(r"\{[^{}]+\}", text)
    free_text = re.sub(r"\{[^{}]+\}", "", text)
    if not set(tokens).issubset(allowed) or "{" in free_text or "}" in free_text:
        raise ValueError("message_template_tokens_invalid")
    summary = "" if channel == "sms" or finance is None else "\n".join((
        f"جمع هزینه: {_persian_number(finance['charges'])} تومان",
        f"تخفیف: {_persian_number(finance['discounts'])} تومان",
        f"تسویه‌شده: {_persian_number(finance['settlements'])} تومان",
    ))
    values = {
        "{نام}": guest_name,
        "{هشتی}": f"هشتی شماره {_persian_number(event.event_number)}: {event.title}",
        "{خلاصه_مالی}": summary,
        "{بدهی}": _persian_number(finance["debt"]) if finance else "",
        "{لینک_پرداخت}": followup_url,
    }
    rendered = re.sub(r"\{[^{}]+\}", lambda match: values[match.group()], text)
    if channel == "sms":
        rendered = re.sub(r"\*\*([^*\n]+)\*\*", r"\1", rendered)
    return "\n".join(line for line in rendered.splitlines() if line.strip())


def _sms_segments(text: str) -> int:
    """Conservative Unicode-SMS estimate; provider may segment differently."""
    return 1 if len(text) <= 70 else (len(text) + 66) // 67


def create_message_preview(
    session: Session, *, event_id: int, body: MessagePreviewRequest,
    actor: Actor, settings: Settings,
) -> dict:
    ids = sorted({item.registration_id for item in body.items})
    with session.begin():
        event = session.get(Event, event_id)
        if event is None:
            raise HTTPException(status_code=404, detail="event_not_found")
        if event.is_cancelled:
            raise HTTPException(status_code=409, detail="event_cancelled")
        rows = financial_repo.message_option_rows(session, event_id, ids)
        rows_by_id = {row.id: row for row in rows}
        if len(rows_by_id) != len(ids):
            raise HTTPException(status_code=404, detail="registration_not_found")
        links = financial_repo.active_guest_bot_links(
            session, [row.guest_id for row in rows]
        )
        options_by_id = {
            row.id: _options_for_row(row, event, settings, links) for row in rows
        }
        followup_url = f"{settings.public_origin}/events/{event_id}?payment=1"
        previews = []
        snapshots = []
        channel_counts = {"sms": 0, "telegram": 0, "bale": 0}
        for selected in body.items:
            row = rows_by_id[selected.registration_id]
            option = options_by_id[selected.registration_id]
            if not option["channels"][selected.channel]:
                raise HTTPException(status_code=422, detail="channel_unavailable")
            wants_bill = selected.kind in {"bill", "combined"}
            wants_survey = selected.kind in {"survey", "combined"}
            if (wants_bill and not option["bill_available"]) or (
                wants_survey and not option["survey_available"]
            ):
                raise HTTPException(status_code=422, detail="message_kind_unavailable")
            state = finance_state_from_totals(
                int(row.charges), int(row.discounts), int(row.net_settlements)
            )
            finance = (
                {
                    "charges": state.active_charges,
                    "discounts": state.active_discounts,
                    "settlements": state.active_settlements,
                    "debt": state.debt,
                }
                if wants_bill else None
            )
            guest_name = f"{row.first_name} {row.last_name}".strip()
            try:
                text = (
                    _render_editable_message(
                        body.editable_text, kind=selected.kind, channel=selected.channel,
                        event=event, guest_name=guest_name, finance=finance,
                        followup_url=followup_url,
                    ) if body.editable_text is not None else _render_shared_message(
                        body.template_text, kind=selected.kind, channel=selected.channel,
                        event=event, guest_name=guest_name, finance=finance,
                        followup_url=followup_url,
                    ) if body.template_text is not None else _render_message(
                        kind=selected.kind, channel=selected.channel, templates=body.templates,
                        event=event, guest_name=guest_name, finance=finance,
                        followup_url=followup_url,
                    )
                )
            except ValueError as exc:
                detail = str(exc)
                if detail not in {
                    "message_template_length_invalid",
                    "message_template_tokens_invalid",
                    "message_template_text_invalid",
                    "survey_payment_claim",
                }:
                    detail = "message_template_invalid"
                raise HTTPException(status_code=422, detail=detail) from None
            if len(text) > (500 if selected.channel == "sms" else 1200):
                raise HTTPException(status_code=422, detail="message_too_long")
            link = links.get((row.guest_id, selected.channel))
            destination = row.phone if selected.channel == "sms" else str(link.platform_chat_id)
            sms_segments = _sms_segments(text) if selected.channel == "sms" else None
            previews.append({
                "registration_id": row.id,
                "guest_name": guest_name,
                "kind": selected.kind,
                "channel": selected.channel,
                "finance": finance,
                "survey_url": event.survey_url if wants_survey else None,
                "body_text": text,
                "sms_segments_estimate": sms_segments,
                "sms_multipart_warning": sms_segments is not None and sms_segments > 1,
            })
            snapshots.append({
                "registration_id": row.id,
                "guest_id": row.guest_id,
                "bot_link_id": link.id if link is not None else None,
                "kind": selected.kind,
                "channel": selected.channel,
                "destination_snapshot": destination,
                "body_text": text,
                "finance_snapshot_json": finance,
                "survey_url_snapshot": event.survey_url if wants_survey else None,
                "attendance": row.attendance,
            })
            channel_counts[selected.channel] += 1
        now = datetime.now(UTC)
        # Keep recently expired drafts so confirmation can report preview_stale.
        session.execute(delete(EventMessageBatch).where(
            EventMessageBatch.status == "draft",
            EventMessageBatch.expires_at < now - timedelta(days=1),
        ))
        batch = EventMessageBatch(
            event_id=event_id,
            created_by=actor.id,
            status="draft",
            draft_json={
                "event_number": event.event_number,
                "event_title": event.title,
                "templates": body.templates.model_dump(),
                "template_text": body.template_text,
                "editable_text": body.editable_text,
                "items": snapshots,
            },
            expires_at=now + timedelta(minutes=10),
        )
        session.add(batch)
        session.flush()
        return {
            "batch_id": batch.id,
            "expires_at": batch.expires_at.isoformat(),
            "items": previews,
            "channel_counts": channel_counts,
        }


def _preview_stale() -> None:
    raise HTTPException(status_code=409, detail="preview_stale")


def _iso(value: datetime | None) -> str | None:
    return value.astimezone(UTC).isoformat() if value is not None else None


def _batch_for_event(session: Session, event_id: int, batch_id: int) -> EventMessageBatch:
    batch = session.get(EventMessageBatch, batch_id)
    if batch is None or batch.event_id != event_id:
        raise HTTPException(status_code=404, detail="message_batch_not_found")
    return batch


def _check_draft(
    session: Session, *, batch: EventMessageBatch, event: Event, settings: Settings,
    only_registration_id: int | None = None, only_channel: str | None = None,
) -> list[dict]:
    draft = batch.draft_json
    if (
        not isinstance(draft, dict)
        or draft.get("event_number") != event.event_number
        or draft.get("event_title") != event.title
        or event.is_cancelled
    ):
        _preview_stale()
    snapshots = draft.get("items")
    if not isinstance(snapshots, list) or not 1 <= len(snapshots) <= 150:
        _preview_stale()
    try:
        templates = MessageTemplates.model_validate(draft["templates"])
        ids = [item["registration_id"] for item in snapshots]
        if any(not isinstance(registration_id, int) for registration_id in ids):
            _preview_stale()
        destinations = [(item["registration_id"], item["channel"]) for item in snapshots]
    except (KeyError, TypeError, ValueError):
        _preview_stale()
    if len(set(destinations)) != len(destinations):
        _preview_stale()
    if only_registration_id is not None:
        snapshots = [item for item in snapshots if item["registration_id"] == only_registration_id
                     and (only_channel is None or item["channel"] == only_channel)]
        if len(snapshots) != 1:
            _preview_stale()
        ids = [only_registration_id]
    else:
        ids = sorted(set(ids))
    # All financial writes take a registration lock; keep the same stable order here.
    locked = session.scalars(
        select(Registration).where(
            Registration.id.in_(ids), Registration.event_id == event.id,
        ).order_by(Registration.id).with_for_update()
    ).all()
    if len(locked) != len(ids):
        _preview_stale()
    rows = financial_repo.message_option_rows(session, event.id, ids)
    by_id = {row.id: row for row in rows}
    if len(by_id) != len(ids):
        _preview_stale()
    links = financial_repo.active_guest_bot_links(session, [row.guest_id for row in rows])
    followup_url = f"{settings.public_origin}/events/{event.id}?payment=1"
    for item in snapshots:
        try:
            row = by_id[item["registration_id"]]
            kind = item["kind"]
            channel = item["channel"]
            wants_bill = kind in {"bill", "combined"}
            wants_survey = kind in {"survey", "combined"}
            if kind not in {"bill", "survey", "combined", "custom"} or channel not in {
                "sms", "telegram", "bale",
            }:
                _preview_stale()
            options = _options_for_row(row, event, settings, links)
            if not options["channels"][channel] or (
                wants_bill and not options["bill_available"]
            ) or (wants_survey and not options["survey_available"]):
                _preview_stale()
            state = finance_state_from_totals(
                int(row.charges), int(row.discounts), int(row.net_settlements)
            )
            finance = ({
                "charges": state.active_charges,
                "discounts": state.active_discounts,
                "settlements": state.active_settlements,
                "debt": state.debt,
            } if wants_bill else None)
            link = links.get((row.guest_id, channel))
            destination = row.phone if channel == "sms" else str(link.platform_chat_id)
            guest_name = f"{row.first_name} {row.last_name}".strip()
            template_text = draft.get("template_text")
            body_text = (
                _render_editable_message(
                    draft["editable_text"], kind=kind, channel=channel, event=event,
                    guest_name=guest_name, finance=finance, followup_url=followup_url,
                ) if draft.get("editable_text") is not None else _render_shared_message(
                    template_text, kind=kind, channel=channel, event=event,
                    guest_name=guest_name, finance=finance, followup_url=followup_url,
                ) if template_text is not None else _render_message(
                    kind=kind, channel=channel, templates=templates, event=event,
                    guest_name=guest_name, finance=finance, followup_url=followup_url,
                )
            )
            if any((
                item["guest_id"] != row.guest_id,
                item["attendance"] != row.attendance,
                item["bot_link_id"] != (link.id if link is not None else None),
                item["destination_snapshot"] != destination,
                item["finance_snapshot_json"] != finance,
                item["survey_url_snapshot"] != (event.survey_url if wants_survey else None),
                item["body_text"] != body_text,
            )):
                _preview_stale()
        except (KeyError, TypeError, AttributeError, ValueError):
            _preview_stale()
    return snapshots


def confirm_message_batch(
    session: Session, *, event_id: int, batch_id: int, actor: Actor, settings: Settings,
) -> dict:
    with session.begin():
        batch = session.scalar(select(EventMessageBatch).where(
            EventMessageBatch.id == batch_id,
            EventMessageBatch.event_id == event_id,
        ).with_for_update())
        if batch is None:
            raise HTTPException(status_code=404, detail="message_batch_not_found")
        if actor.role != "super_admin" and batch.created_by != actor.id:
            raise HTTPException(status_code=403, detail="forbidden")
        if batch.status == "draft":
            if batch.expires_at <= datetime.now(UTC):
                _preview_stale()
            event = session.scalar(select(Event).where(Event.id == event_id).with_for_update())
            if event is None:
                _preview_stale()
            snapshots = _check_draft(session, batch=batch, event=event, settings=settings)
            for item in snapshots:
                session.add(EventMessageDelivery(
                    batch_id=batch.id,
                    registration_id=item["registration_id"],
                    guest_id=item["guest_id"],
                    bot_link_id=item["bot_link_id"],
                    kind=item["kind"],
                    channel=item["channel"],
                    destination_snapshot=item["destination_snapshot"],
                    body_text=item["body_text"],
                    finance_snapshot_json=item["finance_snapshot_json"],
                    survey_url_snapshot=item["survey_url_snapshot"],
                    status="queued",
                ))
            batch.status = "queued"
            batch.confirmed_at = datetime.now(UTC)
            session.flush()
        deliveries = _deliveries_for_batch(session, batch.id)
        return _batch_response(session, batch, deliveries)


def _deliveries_for_batch(session: Session, batch_id: int) -> list[EventMessageDelivery]:
    return list(session.scalars(select(EventMessageDelivery).where(
        EventMessageDelivery.batch_id == batch_id,
    ).order_by(EventMessageDelivery.id)).all())


def _delivery_responses(session: Session, deliveries: list[EventMessageDelivery]) -> list[dict]:
    attempts_by_delivery: dict[int, list[dict]] = {delivery.id: [] for delivery in deliveries}
    if deliveries:
        attempts = session.scalars(select(EventMessageAttempt).where(
            EventMessageAttempt.delivery_id.in_(attempts_by_delivery),
        ).order_by(EventMessageAttempt.delivery_id, EventMessageAttempt.attempt_number)).all()
        for attempt in attempts:
            attempts_by_delivery[attempt.delivery_id].append({
                "attempt_number": attempt.attempt_number,
                "outcome": attempt.outcome,
                "started_at": _iso(attempt.started_at),
                "finished_at": _iso(attempt.finished_at),
                "provider_message_id": attempt.provider_message_id,
                "error_code": attempt.error_code,
            })
    return [{
        "id": delivery.id,
        "batch_id": delivery.batch_id,
        "registration_id": delivery.registration_id,
        "kind": delivery.kind,
        "channel": delivery.channel,
        "sms_destination": (
            delivery.destination_snapshot if delivery.channel == "sms" else None
        ),
        "status": delivery.status,
        "body_text": delivery.body_text,
        "finance_snapshot": delivery.finance_snapshot_json,
        "survey_url_snapshot": delivery.survey_url_snapshot,
        "provider_status": delivery.provider_status,
        "provider_message_id": delivery.provider_message_id,
        "attempt_count": delivery.attempt_count,
        "last_error": delivery.last_error,
        "created_at": _iso(delivery.created_at),
        "sent_at": _iso(delivery.sent_at),
        "delivered_at": _iso(delivery.delivered_at),
        "attempts": attempts_by_delivery[delivery.id],
    } for delivery in deliveries]


def _batch_response(
    session: Session, batch: EventMessageBatch, deliveries: list[EventMessageDelivery],
) -> dict:
    return {
        "batch_id": batch.id,
        "event_id": batch.event_id,
        "status": batch.status,
        "created_at": _iso(batch.created_at),
        "expires_at": _iso(batch.expires_at),
        "confirmed_at": _iso(batch.confirmed_at),
        "deliveries": _delivery_responses(session, deliveries),
    }


def get_message_batch(
    session: Session, *, event_id: int, batch_id: int, actor: Actor,
) -> dict:
    batch = _batch_for_event(session, event_id, batch_id)
    if batch.status == "draft" and actor.role != "super_admin" and batch.created_by != actor.id:
        raise HTTPException(status_code=403, detail="forbidden")
    return _batch_response(session, batch, _deliveries_for_batch(session, batch_id))


def get_registration_message_history(
    session: Session, *, event_id: int, registration_id: int, limit: int, offset: int,
) -> dict:
    registration = session.get(Registration, registration_id)
    if registration is None or registration.event_id != event_id:
        raise HTTPException(status_code=404, detail="registration_not_found")
    deliveries = session.scalars(
        select(EventMessageDelivery).join(EventMessageBatch).where(
            EventMessageBatch.event_id == event_id,
            EventMessageDelivery.registration_id == registration_id,
        ).order_by(
            EventMessageDelivery.created_at.desc(), EventMessageDelivery.id.desc(),
        ).limit(limit).offset(offset)
    ).all()
    return {
        "registration_id": registration_id,
        "items": _delivery_responses(session, list(deliveries)),
    }
