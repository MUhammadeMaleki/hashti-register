"""Campaign audience selection, template rendering, preview, confirmation, cancel, and retry."""

import math
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.bot.messages import (
    format_event_label,
    format_event_location,
    format_event_time,
    format_toman,
    persian_digits,
)
from app.core.config import Settings
from app.core.storage import uploads_root
from app.models import Campaign, CampaignDelivery, Event, Guest, Location, User
from app.repositories import campaigns as camp_repo
from app.repositories import events as events_repo
from app.schemas.campaigns import (
    AudienceSelectRequest,
    CampaignPreviewRequest,
    CampaignRetryRequest,
)
from app.services.auth import Actor
from app.services.guests import normalize_phone
from app.services.locations import log_change

MAX_CAMPAIGN_RECIPIENTS = 1000
DRAFT_TTL = timedelta(minutes=30)
POSTER_CAPTION_LIMIT = 950
TEXT_MESSAGE_LIMIT = 3500
SMS_MESSAGE_LIMIT = 900
RECENT_EVENT_CAMPAIGN_WINDOW = timedelta(hours=24)

_VALID_PHONE = re.compile(r"09[0-9]{9}")
_TOKEN_RE = re.compile(r"\{([^{}]+)\}")
_BOLD_RE = re.compile(r"\*\*([^*\n]+)\*\*")

GENERAL_TOKENS = ("نام", "نام_کامل")
EVENT_TOKENS = (
    "نام",
    "نام_کامل",
    "هشتی",
    "عنوان_هشتی",
    "زمان_هشتی",
    "مکان_هشتی",
    "ورودی",
    "جزئیات_هشتی",
    "لینک_هشتی",
)

DEFAULT_TEMPLATES = {
    "event_invite": (
        "سلام {نام} عزیز،\n"
        "دعوتت می‌کنیم به **«{هشتی} — {عنوان_هشتی}»**!\n"
        "🗓 زمان: {زمان_هشتی}\n"
        "📍 مکان: {مکان_هشتی}\n"
        "🎟 ورودی: {ورودی}\n\n"
        "{جزئیات_هشتی}\n\n"
        "برای ثبت‌نام مستقیم یکی از دکمه‌های زیر رو بزن 👇"
    ),
    "event_invite_sms": (
        "سلام {نام} عزیز، دعوت به {هشتی} ({عنوان_هشتی})\n"
        "زمان: {زمان_هشتی}\n"
        "ثبت‌نام: {لینک_هشتی}"
    ),
    "general": "سلام {نام} عزیز،\n",
    "general_sms": "سلام {نام}\n",
}


def _persian_phone_ok(phone: str) -> bool:
    return bool(_VALID_PHONE.fullmatch(phone or ""))


def _enabled_channels(settings: Settings) -> dict[str, bool]:
    return {
        "telegram": settings.telegram_bot_enabled,
        "bale": settings.bale_bot_enabled,
        "sms": settings.kavenegar_enabled,
    }


def _guest_channels(
    guest: Guest, links: dict[tuple[int, str], object], settings: Settings
) -> dict[str, bool]:
    return {
        "telegram": settings.telegram_bot_enabled and (guest.id, "telegram") in links,
        "bale": settings.bale_bot_enabled and (guest.id, "bale") in links,
        "sms": settings.kavenegar_enabled and _persian_phone_ok(guest.phone),
    }


def _normalize_search_phone(q: str) -> tuple[str | None, str]:
    cleaned = q.strip()
    if not cleaned:
        return None, ""
    digits = "".join(ch for ch in cleaned if ch.isdigit())
    try:
        return normalize_phone(cleaned), digits
    except ValueError:
        return None, digits or cleaned


def estimate_sms_parts(text: str) -> int:
    if not text:
        return 0
    is_ascii = all(ord(ch) < 128 for ch in text)
    if is_ascii:
        return 1 if len(text) <= 160 else math.ceil(len(text) / 153)
    return 1 if len(text) <= 70 else math.ceil(len(text) / 67)


def strip_markdown_bold(text: str) -> str:
    return _BOLD_RE.sub(r"\1", text)


def poster_file_path(event: Event) -> Path | None:
    if not event.poster_path:
        return None
    root = (uploads_root() / "posters").resolve()
    candidate = (root / event.poster_path).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        return None
    return candidate


def _validate_template(template: str, *, kind: str) -> None:
    if template.count("{") != template.count("}"):
        raise HTTPException(status_code=422, detail="campaign_template_tokens_invalid")
    allowed = set(EVENT_TOKENS if kind == "event_invite" else GENERAL_TOKENS)
    for match in _TOKEN_RE.finditer(template):
        if match.group(1) not in allowed:
            raise HTTPException(status_code=422, detail="campaign_template_tokens_invalid")


def _event_context(
    session: Session, event: Event, *, public_origin: str, campaign_id: int | None, channel: str
) -> dict[str, str]:
    location = session.get(Location, event.location_id) if event.location_id else None
    event_url = f"{public_origin.rstrip('/')}/events/{event.id}"
    if channel == "sms" and campaign_id is not None:
        event_url = f"{event_url}?c={campaign_id}"
    fee_text = "رایگان" if event.entry_fee == 0 else format_toman(event.entry_fee)
    detail_parts: list[str] = []
    if event.description and event.description.strip():
        detail_parts.append(persian_digits(event.description.strip()))
    if event.hosts and event.hosts.strip():
        detail_parts.append(f"🎙 میزبانان: {persian_digits(event.hosts.strip())}")
    if event.public_note and event.public_note.strip():
        detail_parts.append(f"📌 {persian_digits(event.public_note.strip())}")
    return {
        "هشتی": format_event_label(event.event_number),
        "عنوان_هشتی": persian_digits(event.title),
        "زمان_هشتی": format_event_time(
            time_mode=event.time_mode,
            event_date=event.event_date,
            start_time=event.start_time,
            time_text=event.time_text,
        ),
        "مکان_هشتی": format_event_location(
            location_mode=event.location_mode,
            location_title=location.title if location else None,
            location_address=location.address if location else None,
            location_text=event.location_text,
        ),
        "ورودی": fee_text,
        "جزئیات_هشتی": "\n".join(detail_parts),
        "لینک_هشتی": event_url,
    }


def render_campaign_body(
    session: Session,
    *,
    template: str,
    guest: Guest,
    event: Event | None,
    public_origin: str,
    campaign_id: int | None,
    channel: str,
    include_poster: bool,
) -> str:
    full_name = f"{guest.first_name} {guest.last_name}".strip()
    values = {
        "نام": guest.first_name.strip() or full_name,
        "نام_کامل": full_name,
    }
    if event is not None:
        values.update(
            _event_context(
                session,
                event,
                public_origin=public_origin,
                campaign_id=campaign_id,
                channel=channel,
            )
        )
    rendered = _TOKEN_RE.sub(lambda m: values.get(m.group(1), m.group(0)), template)
    rendered = re.sub(r"\n{3,}", "\n\n", rendered).strip()
    if channel == "sms":
        rendered = strip_markdown_bold(rendered)
        if len(rendered) > SMS_MESSAGE_LIMIT:
            raise HTTPException(status_code=422, detail="campaign_message_too_long")
    else:
        limit = POSTER_CAPTION_LIMIT if include_poster else TEXT_MESSAGE_LIMIT
        if len(rendered) > limit:
            detail = "campaign_caption_too_long" if include_poster else "campaign_message_too_long"
            raise HTTPException(status_code=422, detail=detail)
    if not rendered:
        raise HTTPException(status_code=422, detail="campaign_template_empty")
    return rendered


def campaign_defaults(session: Session, *, event_id: int | None, settings: Settings) -> dict:
    events = camp_repo.event_choices_for_campaigns(session)
    selected_event = None
    if event_id is not None:
        ev = session.get(Event, event_id)
        if ev is not None and not ev.is_cancelled:
            selected_event = ev
    return {
        "enabled_channels": _enabled_channels(settings),
        "templates": DEFAULT_TEMPLATES,
        "tokens": {
            "general": [f"{{{tok}}}" for tok in GENERAL_TOKENS],
            "event_invite": [f"{{{tok}}}" for tok in EVENT_TOKENS],
        },
        "limits": {
            "max_recipients": MAX_CAMPAIGN_RECIPIENTS,
            "poster_caption_max": POSTER_CAPTION_LIMIT,
            "text_max": TEXT_MESSAGE_LIMIT,
            "sms_max": SMS_MESSAGE_LIMIT,
        },
        "events": [
            {
                "id": ev.id,
                "event_number": ev.event_number,
                "title": ev.title,
                "registration_status": ev.registration_status,
                "has_poster": poster_file_path(ev) is not None,
                "poster_url": f"/api/public/events/{ev.id}/poster" if ev.poster_path else None,
                "entry_fee": ev.entry_fee,
                "time_summary": format_event_time(
                    time_mode=ev.time_mode,
                    event_date=ev.event_date,
                    start_time=ev.start_time,
                    time_text=ev.time_text,
                ),
            }
            for ev in events
        ],
        "selected_event_id": selected_event.id if selected_event else None,
    }


def list_audience(
    session: Session,
    *,
    q: str,
    interest_tag_ids: list[int],
    attended_event_ids: list[int],
    attendance_history: str,
    finance_filter: str,
    channel_filter: str,
    age_min: int | None,
    age_max: int | None,
    gender: str | None,
    target_event_id: int | None,
    exclude_registered: bool,
    limit: int,
    offset: int,
    settings: Settings,
) -> dict:
    normalized_phone, phone_term = _normalize_search_phone(q)
    filters = camp_repo.audience_filters(
        q=q,
        normalized_phone=normalized_phone,
        phone_term=phone_term,
        interest_tag_ids=interest_tag_ids,
        attended_event_ids=attended_event_ids,
        attendance_history=attendance_history,
        finance_filter=finance_filter,
        channel_filter=channel_filter,
        age_min=age_min,
        age_max=age_max,
        gender=gender,
        target_event_id=target_event_id,
        exclude_registered=exclude_registered,
    )
    total, guests = camp_repo.audience_page(session, filters=filters, limit=limit, offset=offset)
    guest_ids = [g.id for g in guests]
    links = camp_repo.active_guest_bot_links(session, guest_ids)
    tags_map = camp_repo.guest_tags_map(session, guest_ids)
    attended = camp_repo.guest_attended_counts(session, guest_ids)
    wallets = camp_repo.guest_wallet_balances(session, guest_ids)
    debts = camp_repo.guest_debts(session, guest_ids)
    registered = (
        camp_repo.active_registered_guest_ids(session, target_event_id, guest_ids)
        if target_event_id is not None
        else set()
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "enabled_channels": _enabled_channels(settings),
        "items": [
            {
                "guest_id": guest.id,
                "first_name": guest.first_name,
                "last_name": guest.last_name,
                "full_name": f"{guest.first_name} {guest.last_name}".strip(),
                "phone": guest.phone,
                "attended_count": attended.get(guest.id, 0),
                "wallet_balance": wallets.get(guest.id, 0),
                "total_debt": debts.get(guest.id, 0),
                "tags": tags_map.get(guest.id, []),
                "already_registered": guest.id in registered,
                "channels": _guest_channels(guest, links, settings),
            }
            for guest in guests
        ],
    }


def select_audience(
    session: Session, *, body: AudienceSelectRequest, settings: Settings
) -> dict:
    normalized_phone, phone_term = _normalize_search_phone(body.q)
    filters = camp_repo.audience_filters(
        q=body.q,
        normalized_phone=normalized_phone,
        phone_term=phone_term,
        interest_tag_ids=body.interest_tag_ids,
        attended_event_ids=body.attended_event_ids,
        attendance_history=body.attendance_history,
        finance_filter=body.finance_filter,
        channel_filter=body.channel_filter,
        age_min=body.age_min,
        age_max=body.age_max,
        gender=body.gender,
        target_event_id=body.target_event_id,
        exclude_registered=body.exclude_registered,
    )
    total_matched, guests = camp_repo.audience_all_guests(
        session, filters=filters, max_count=MAX_CAMPAIGN_RECIPIENTS
    )
    links = camp_repo.active_guest_bot_links(session, [g.id for g in guests])
    items: list[dict] = []
    for guest in guests:
        ch = _guest_channels(guest, links, settings)
        if body.mode == "channel":
            assert body.channel is not None
            if ch[body.channel]:
                items.append({"guest_id": guest.id, "channel": body.channel})
        else:
            # Smart free-first priority: Telegram -> Bale -> SMS
            for preferred in ("telegram", "bale", "sms"):
                if ch[preferred]:
                    items.append({"guest_id": guest.id, "channel": preferred})
                    break
    return {
        "total_matched": total_matched,
        "truncated": total_matched > MAX_CAMPAIGN_RECIPIENTS,
        "max_recipients": MAX_CAMPAIGN_RECIPIENTS,
        "items": items,
    }


def _resolve_validated_selections(
    session: Session,
    *,
    selections: list[dict],
    kind: str,
    event: Event | None,
    include_poster: bool,
    message_template: str,
    sms_template: str | None,
    campaign_id: int | None,
    settings: Settings,
) -> list[dict]:
    if not selections:
        raise HTTPException(status_code=422, detail="campaign_empty_selection")
    seen_pairs: set[tuple[int, str]] = set()
    unique_guests: list[int] = []
    seen_guests: set[int] = set()
    for sel in selections:
        pair = (int(sel["guest_id"]), str(sel["channel"]))
        if pair in seen_pairs:
            raise HTTPException(status_code=422, detail="duplicate_campaign_selection")
        seen_pairs.add(pair)
        if pair[0] not in seen_guests:
            seen_guests.add(pair[0])
            unique_guests.append(pair[0])
    if len(unique_guests) > MAX_CAMPAIGN_RECIPIENTS:
        raise HTTPException(status_code=422, detail="campaign_too_many_recipients")

    if kind == "event_invite":
        if event is None:
            raise HTTPException(status_code=404, detail="event_not_found")
        if event.is_cancelled:
            raise HTTPException(status_code=409, detail="event_cancelled")
        if include_poster and poster_file_path(event) is None:
            raise HTTPException(status_code=422, detail="event_poster_missing")

    guests_map = camp_repo.guests_by_ids(session, unique_guests)
    if len(guests_map) != len(unique_guests):
        raise HTTPException(status_code=404, detail="guest_not_found")
    links = camp_repo.active_guest_bot_links(session, unique_guests)

    resolved: list[dict] = []
    for sel in selections:
        guest_id = int(sel["guest_id"])
        channel = str(sel["channel"])
        guest = guests_map[guest_id]
        available = _guest_channels(guest, links, settings)
        if not available.get(channel, False):
            raise HTTPException(status_code=422, detail="channel_unavailable")
        if channel == "sms":
            bot_link_id = None
            destination = guest.phone
            template = sms_template or message_template
        else:
            link = links[(guest_id, channel)]
            bot_link_id = link.id
            destination = str(link.platform_chat_id)
            template = message_template
        body_text = render_campaign_body(
            session,
            template=template,
            guest=guest,
            event=event,
            public_origin=settings.public_origin,
            campaign_id=campaign_id,
            channel=channel,
            include_poster=include_poster and channel != "sms",
        )
        resolved.append(
            {
                "guest_id": guest_id,
                "guest_name": f"{guest.first_name} {guest.last_name}".strip(),
                "channel": channel,
                "bot_link_id": bot_link_id,
                "destination_snapshot": destination,
                "body_text": body_text,
            }
        )
    return resolved


def create_campaign_preview(
    session: Session,
    *,
    body: CampaignPreviewRequest,
    actor: Actor,
    settings: Settings,
) -> dict:
    _validate_template(body.message_template, kind=body.kind)
    if body.sms_template is not None:
        _validate_template(body.sms_template, kind=body.kind)
    now = datetime.now(UTC)
    expires_at = now + DRAFT_TTL
    raw_selections = [{"guest_id": s.guest_id, "channel": s.channel} for s in body.selections]

    with session.begin():
        event = session.get(Event, body.target_event_id) if body.target_event_id else None
        if (
            body.source_campaign_id is not None
            and session.get(Campaign, body.source_campaign_id) is None
        ):
            raise HTTPException(status_code=404, detail="campaign_not_found")
        # Create draft first so campaign.id is available for real ?c={id} links in SMS preview
        draft = Campaign(
            title=body.title,
            kind=body.kind,
            target_event_id=body.target_event_id,
            include_poster=body.include_poster,
            include_register_buttons=(
                body.include_register_buttons if body.kind == "event_invite" else False
            ),
            status="draft",
            message_template=body.message_template,
            sms_template=body.sms_template,
            audience_filter_json=body.audience_filter,
            draft_json={"selections": raw_selections},
            source_campaign_id=body.source_campaign_id,
            created_by=actor.id,
            expires_at=expires_at,
        )
        session.add(draft)
        session.flush()

        resolved = _resolve_validated_selections(
            session,
            selections=raw_selections,
            kind=body.kind,
            event=event,
            include_poster=body.include_poster,
            message_template=body.message_template,
            sms_template=body.sms_template,
            campaign_id=draft.id,
            settings=settings,
        )
        draft.draft_json = {
            "selections": raw_selections,
            "snapshot": [
                {
                    "guest_id": item["guest_id"],
                    "channel": item["channel"],
                    "bot_link_id": item["bot_link_id"],
                    "destination_snapshot": item["destination_snapshot"],
                    "body_text": item["body_text"],
                }
                for item in resolved
            ],
        }

        guest_ids = list({item["guest_id"] for item in resolved})
        already_registered = (
            camp_repo.active_registered_guest_ids(session, event.id, guest_ids)
            if event is not None
            else set()
        )
        recent_invited = (
            camp_repo.recent_event_campaign_guest_ids(
                session,
                event_id=event.id,
                guest_ids=guest_ids,
                since=now - RECENT_EVENT_CAMPAIGN_WINDOW,
            )
            if event is not None
            else set()
        )
        channel_counts = {"telegram": 0, "bale": 0, "sms": 0}
        per_guest_channels: dict[int, int] = {}
        sms_parts_total = 0
        sample_bot = None
        sample_sms = None
        for item in resolved:
            ch = item["channel"]
            channel_counts[ch] += 1
            per_guest_channels[item["guest_id"]] = per_guest_channels.get(item["guest_id"], 0) + 1
            if ch == "sms":
                parts = estimate_sms_parts(item["body_text"])
                sms_parts_total += parts
                if sample_sms is None:
                    sample_sms = {
                        "guest_name": item["guest_name"],
                        "body_text": item["body_text"],
                        "parts": parts,
                    }
            elif sample_bot is None:
                sample_bot = {
                    "channel": ch,
                    "guest_name": item["guest_name"],
                    "body_text": item["body_text"],
                }

        multi_channel_guests = sum(1 for count in per_guest_channels.values() if count > 1)
        warnings = {
            "already_registered_count": len(already_registered),
            "recent_same_event_count": len(recent_invited),
            "multi_channel_guest_count": multi_channel_guests,
        }
        log_change(
            session,
            actor=actor,
            action="campaign.preview_created",
            entity_type="campaign",
            entity_id=draft.id,
            after={
                "title": draft.title,
                "kind": draft.kind,
                "target_event_id": draft.target_event_id,
                "recipient_count": len(guest_ids),
                "channel_counts": channel_counts,
            },
        )
        campaign_id = draft.id
        poster_url = (
            f"/api/public/events/{event.id}/poster"
            if (event is not None and body.include_poster and event.poster_path)
            else None
        )

    return {
        "campaign_id": campaign_id,
        "expires_at": expires_at.isoformat(),
        "recipient_count": len(guest_ids),
        "delivery_count": len(resolved),
        "channel_counts": channel_counts,
        "sms_parts_total": sms_parts_total,
        "include_poster": body.include_poster,
        "poster_url": poster_url,
        "include_register_buttons": (
            body.include_register_buttons if body.kind == "event_invite" else False
        ),
        "sample_bot": sample_bot,
        "sample_sms": sample_sms,
        "warnings": warnings,
        "items": [
            {
                "guest_id": item["guest_id"],
                "guest_name": item["guest_name"],
                "channel": item["channel"],
                "already_registered": item["guest_id"] in already_registered,
                "recent_same_event": item["guest_id"] in recent_invited,
            }
            for item in resolved[:100]
        ],
    }


def confirm_campaign(
    session: Session, *, campaign_id: int, actor: Actor, settings: Settings
) -> dict:
    now = datetime.now(UTC)
    with session.begin():
        campaign = camp_repo.campaign_for_update(session, campaign_id)
        if campaign is None:
            raise HTTPException(status_code=404, detail="campaign_not_found")
        if campaign.status != "draft":
            raise HTTPException(status_code=409, detail="campaign_already_confirmed")
        if campaign.expires_at <= now:
            raise HTTPException(status_code=409, detail="preview_stale")

        event = (
            events_repo.event_for_update(session, campaign.target_event_id)
            if campaign.target_event_id is not None
            else None
        )
        selections = list(campaign.draft_json.get("selections", []))
        expected_snapshot = list(campaign.draft_json.get("snapshot", []))
        try:
            resolved = _resolve_validated_selections(
                session,
                selections=selections,
                kind=campaign.kind,
                event=event,
                include_poster=campaign.include_poster,
                message_template=campaign.message_template,
                sms_template=campaign.sms_template,
                campaign_id=campaign.id,
                settings=settings,
            )
        except HTTPException:
            raise HTTPException(status_code=409, detail="preview_stale") from None

        current_snapshot = [
            {
                "guest_id": item["guest_id"],
                "channel": item["channel"],
                "bot_link_id": item["bot_link_id"],
                "destination_snapshot": item["destination_snapshot"],
                "body_text": item["body_text"],
            }
            for item in resolved
        ]
        if current_snapshot != expected_snapshot:
            raise HTTPException(status_code=409, detail="preview_stale")

        campaign.status = "queued"
        campaign.confirmed_at = now
        for item in resolved:
            sms_local_id = (
                camp_repo.next_campaign_sms_local_id(session)
                if item["channel"] == "sms"
                else None
            )
            session.add(
                CampaignDelivery(
                    campaign_id=campaign.id,
                    guest_id=item["guest_id"],
                    channel=item["channel"],
                    bot_link_id=item["bot_link_id"],
                    destination_snapshot=item["destination_snapshot"],
                    body_text=item["body_text"],
                    sms_local_id=sms_local_id,
                    status="queued",
                )
            )
        session.flush()
        log_change(
            session,
            actor=actor,
            action="campaign.confirmed",
            entity_type="campaign",
            entity_id=campaign.id,
            after={"delivery_count": len(resolved)},
        )
    return get_campaign_detail(session, campaign_id=campaign_id)


def cancel_campaign(session: Session, *, campaign_id: int, actor: Actor) -> dict:
    now = datetime.now(UTC)
    with session.begin():
        campaign = camp_repo.campaign_for_update(session, campaign_id)
        if campaign is None:
            raise HTTPException(status_code=404, detail="campaign_not_found")
        if campaign.status == "draft":
            raise HTTPException(status_code=409, detail="campaign_not_confirmed")
        queued_rows = list(
            session.scalars(
                select(CampaignDelivery)
                .where(
                    CampaignDelivery.campaign_id == campaign.id,
                    CampaignDelivery.status == "queued",
                )
                .with_for_update()
            ).all()
        )
        for row in queued_rows:
            row.status = "cancelled"
            row.updated_at = now
        if campaign.status != "cancelled":
            campaign.status = "cancelled"
            campaign.cancelled_at = now
        log_change(
            session,
            actor=actor,
            action="campaign.cancelled",
            entity_type="campaign",
            entity_id=campaign.id,
            after={"cancelled_deliveries": len(queued_rows)},
        )
    return get_campaign_detail(session, campaign_id=campaign_id)


def retry_campaign_deliveries(
    session: Session,
    *,
    campaign_id: int,
    body: CampaignRetryRequest,
    actor: Actor,
    settings: Settings,
) -> dict:
    now = datetime.now(UTC)
    with session.begin():
        campaign = camp_repo.campaign_for_update(session, campaign_id)
        if campaign is None:
            raise HTTPException(status_code=404, detail="campaign_not_found")
        if campaign.status == "draft":
            raise HTTPException(status_code=409, detail="campaign_not_confirmed")

        event = (
            events_repo.event_for_update(session, campaign.target_event_id)
            if campaign.target_event_id is not None
            else None
        )
        if event is not None and event.is_cancelled:
            raise HTTPException(status_code=409, detail="event_cancelled")
        if campaign.include_poster and (event is None or poster_file_path(event) is None):
            raise HTTPException(status_code=422, detail="event_poster_missing")

        rows = list(
            session.scalars(
                select(CampaignDelivery)
                .where(
                    CampaignDelivery.campaign_id == campaign.id,
                    CampaignDelivery.id.in_(body.delivery_ids),
                )
                .order_by(CampaignDelivery.id)
                .with_for_update()
            ).all()
        )
        if len(rows) != len(body.delivery_ids):
            raise HTTPException(status_code=404, detail="delivery_not_found")

        allowed_statuses = {"failed", "unknown"} if body.acknowledge_unknown else {"failed"}
        for row in rows:
            if row.status not in allowed_statuses:
                raise HTTPException(status_code=409, detail="delivery_not_retryable")

        guest_ids = list({row.guest_id for row in rows})
        guests_map = camp_repo.guests_by_ids(session, guest_ids)
        links = camp_repo.active_guest_bot_links(session, guest_ids)

        retried_ids: list[int] = []
        for row in rows:
            guest = guests_map.get(row.guest_id)
            if guest is None:
                raise HTTPException(status_code=422, detail="channel_unavailable")
            available = _guest_channels(guest, links, settings)
            if not available.get(row.channel, False):
                raise HTTPException(status_code=422, detail="channel_unavailable")
            if row.channel == "sms":
                row.destination_snapshot = guest.phone
                row.sms_local_id = camp_repo.next_campaign_sms_local_id(session)
            else:
                link = links[(row.guest_id, row.channel)]
                row.bot_link_id = link.id
                row.destination_snapshot = str(link.platform_chat_id)
            row.status = "queued"
            row.failure_kind = None
            row.next_retry_at = None
            row.auto_retry_count = 0
            row.last_error = None
            row.provider_message_id = None
            row.provider_status = None
            row.updated_at = now
            retried_ids.append(row.id)

        if campaign.status == "cancelled":
            campaign.status = "queued"
            campaign.cancelled_at = None

        log_change(
            session,
            actor=actor,
            action="campaign.retried",
            entity_type="campaign",
            entity_id=campaign.id,
            after={
                "retried_count": len(retried_ids),
                "acknowledge_unknown": body.acknowledge_unknown,
            },
        )
    detail = get_campaign_detail(session, campaign_id=campaign_id)
    detail["retried_count"] = len(retried_ids)
    return detail


def _campaign_summary_status(campaign: Campaign, stats: dict) -> str:
    if campaign.status == "draft":
        return "draft"
    if stats["queued"] > 0 or stats["processing"] > 0:
        return "sending"
    if campaign.status == "cancelled" and stats["cancelled"] > 0:
        return "cancelled"
    return "completed"


def list_campaigns(session: Session, *, limit: int = 30, offset: int = 0) -> dict:
    total, rows = camp_repo.list_campaigns_page(session, limit=limit, offset=offset)
    campaign_ids = [camp.id for camp, _, _ in rows]
    stats_map = camp_repo.campaign_delivery_stats(session, campaign_ids)
    unique_counts = camp_repo.campaign_unique_recipient_counts(session, campaign_ids)
    items = []
    for campaign, creator_name, event in rows:
        stats = stats_map[campaign.id]
        conversion = camp_repo.campaign_conversion_stats(session, campaign)
        items.append(
            {
                "id": campaign.id,
                "title": campaign.title,
                "kind": campaign.kind,
                "target_event": (
                    {
                        "id": event.id,
                        "event_number": event.event_number,
                        "title": event.title,
                    }
                    if event is not None
                    else None
                ),
                "include_poster": campaign.include_poster,
                "status": _campaign_summary_status(campaign, stats),
                "raw_status": campaign.status,
                "created_by_name": creator_name,
                "created_at": campaign.created_at.isoformat(),
                "confirmed_at": (
                    campaign.confirmed_at.isoformat() if campaign.confirmed_at else None
                ),
                "recipient_count": unique_counts.get(campaign.id, 0),
                "stats": stats,
                "conversion": conversion,
            }
        )
    return {"total": total, "limit": limit, "offset": offset, "items": items}


def get_campaign_detail(
    session: Session,
    *,
    campaign_id: int,
    status: str | None = None,
    channel: str | None = None,
    failure_kind: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    campaign = session.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="campaign_not_found")
    creator = session.get(User, campaign.created_by)
    event = session.get(Event, campaign.target_event_id) if campaign.target_event_id else None
    stats = camp_repo.campaign_delivery_stats(session, [campaign.id])[campaign.id]
    unique_count = camp_repo.campaign_unique_recipient_counts(session, [campaign.id]).get(
        campaign.id, 0
    )
    conversion = camp_repo.campaign_conversion_stats(session, campaign)
    total_deliveries, rows = camp_repo.campaign_deliveries_page(
        session,
        campaign_id=campaign.id,
        status=status,
        channel=channel,
        failure_kind=failure_kind,
        limit=limit,
        offset=offset,
    )
    return {
        "id": campaign.id,
        "title": campaign.title,
        "kind": campaign.kind,
        "target_event": (
            {
                "id": event.id,
                "event_number": event.event_number,
                "title": event.title,
                "is_cancelled": event.is_cancelled,
                "poster_url": (
                    f"/api/public/events/{event.id}/poster" if event.poster_path else None
                ),
            }
            if event is not None
            else None
        ),
        "include_poster": campaign.include_poster,
        "include_register_buttons": campaign.include_register_buttons,
        "message_template": campaign.message_template,
        "sms_template": campaign.sms_template,
        "audience_filter": campaign.audience_filter_json,
        "source_campaign_id": campaign.source_campaign_id,
        "status": _campaign_summary_status(campaign, stats),
        "raw_status": campaign.status,
        "created_by_name": creator.full_name if creator else "",
        "created_at": campaign.created_at.isoformat(),
        "confirmed_at": campaign.confirmed_at.isoformat() if campaign.confirmed_at else None,
        "cancelled_at": campaign.cancelled_at.isoformat() if campaign.cancelled_at else None,
        "recipient_count": unique_count,
        "stats": stats,
        "conversion": conversion,
        "deliveries": {
            "total": total_deliveries,
            "limit": limit,
            "offset": offset,
            "items": [
                {
                    "id": delivery.id,
                    "guest_id": delivery.guest_id,
                    "guest_name": f"{guest.first_name} {guest.last_name}".strip(),
                    "phone": guest.phone,
                    "channel": delivery.channel,
                    "destination": delivery.destination_snapshot,
                    "body_text": delivery.body_text,
                    "status": delivery.status,
                    "failure_kind": delivery.failure_kind,
                    "attempt_count": delivery.attempt_count,
                    "last_error": delivery.last_error,
                    "clicked_at": delivery.clicked_at.isoformat() if delivery.clicked_at else None,
                    "sent_at": delivery.sent_at.isoformat() if delivery.sent_at else None,
                    "delivered_at": (
                        delivery.delivered_at.isoformat() if delivery.delivered_at else None
                    ),
                    "updated_at": delivery.updated_at.isoformat(),
                }
                for delivery, guest in rows
            ],
        },
    }
