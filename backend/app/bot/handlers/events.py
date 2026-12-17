"""Handlers for viewing open upcoming events and public event details."""

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.bot.clients.base import BotPlatformClient, NormalizedUpdate
from app.bot.fsm import locked_conversation
from app.bot.handlers.common import answer_callback_safely, send_home_menu
from app.bot.keyboards import (
    BTN_EVENTS,
    LEGACY_BTN_EVENTS,
    event_detail_keyboard,
    events_list_keyboard,
)
from app.bot.messages import (
    ERROR_MESSAGES,
    format_event_detail,
    format_event_label,
    format_events_list_message,
    persian_digits,
)
from app.models import Event
from app.repositories import bot as bot_repo
from app.repositories import events as events_repo
from app.services.events import POSTER_DIR
from app.services.public import public_event
from app.services.registrations import record_campaign_bot_click

TEHRAN_TZ = ZoneInfo("Asia/Tehran")
MAX_CAPTION_LENGTH = 1024


def _tehran_now() -> datetime:
    return datetime.now(TEHRAN_TZ)


def is_event_upcoming(event: Event, *, now: datetime | None = None) -> bool:
    current = now or _tehran_now()
    today = current.date()
    current_time = current.time().replace(tzinfo=None)
    if event.is_cancelled or event.is_historical_import:
        return False
    if event.event_date is None or event.event_date > today:
        return True
    if event.event_date < today:
        return False
    return event.start_time is None or event.start_time >= current_time


def list_open_upcoming_events(
    session: Session, *, now: datetime | None = None, limit: int = 50
) -> list[dict]:
    current = now or _tehran_now()
    filters = events_repo.event_filters(
        cancelled=False,
        date_from=None,
        date_to=None,
        period="upcoming",
        registration_status="open",
        q="",
        today=current.date(),
        current_time=current.time().replace(tzinfo=None),
    )
    rows = list(
        session.scalars(
            select(Event)
            .where(*filters)
            .order_by(Event.event_date.asc().nulls_last(), Event.event_number.asc())
            .limit(limit)
        ).all()
    )
    return [public_event(session, event) for event in rows]


def load_open_event_for_bot(
    session: Session, event_id: int, *, now: datetime | None = None
) -> tuple[dict | None, Path | None, str | None]:
    """Return (public_event_dict, poster_path_or_none, error_code_or_none)."""
    event = events_repo.get_event(session, event_id)
    if event is None or event.is_historical_import:
        return None, None, "event_not_found"
    if event.is_cancelled:
        return None, None, "event_cancelled"
    if event.registration_status != "open":
        return None, None, "registration_closed"
    if not is_event_upcoming(event, now=now):
        return None, None, "event_not_found"

    poster: Path | None = None
    if event.poster_path:
        candidate = POSTER_DIR / event.poster_path
        if candidate.name == event.poster_path and candidate.is_file():
            poster = candidate
    return public_event(session, event), poster, None


def _send_events_list(
    session_factory: sessionmaker[Session],
    client: BotPlatformClient,
    *,
    platform: str,
    chat_id: int,
    user_id: int,
) -> None:
    with session_factory() as session:
        events = list_open_upcoming_events(session)

    if not events:
        send_home_menu(
            session_factory,
            client,
            platform=platform,  # type: ignore[arg-type]
            chat_id=chat_id,
            user_id=user_id,
            prefix=ERROR_MESSAGES["no_open_events"],
            include_welcome=False,
        )
        return

    client.send_message(
        chat_id,
        format_events_list_message(events),
        reply_markup=events_list_keyboard(events),
    )


def _send_event_detail(
    session_factory: sessionmaker[Session],
    client: BotPlatformClient,
    *,
    platform: str,
    chat_id: int,
    user_id: int,
    event_id: int,
    campaign_id: int | None = None,
) -> None:
    with session_factory() as session:
        detail, poster_path, error_code = load_open_event_for_bot(session, event_id)

    if error_code is not None or detail is None:
        prefix = ERROR_MESSAGES.get(
            error_code or "event_not_found", ERROR_MESSAGES["event_not_found"]
        )
        send_home_menu(
            session_factory,
            client,
            platform=platform,  # type: ignore[arg-type]
            chat_id=chat_id,
            user_id=user_id,
            prefix=prefix,
        )
        return

    location = detail.get("location") or {}
    text = format_event_detail(
        event_number=detail["event_number"],
        title=detail["title"],
        time_mode=detail["time_mode"],
        event_date=detail["event_date"],
        start_time=detail["start_time"],
        time_text=detail["time_text"],
        location_mode=detail["location_mode"],
        location_title=location.get("title"),
        location_address=location.get("address"),
        location_text=detail.get("location_text"),
        entry_fee=int(detail.get("entry_fee") or 0),
        description=detail.get("description"),
        hosts=detail.get("hosts"),
        public_note=detail.get("public_note"),
    )
    keyboard = event_detail_keyboard(detail["id"], campaign_id=campaign_id)

    if poster_path is not None:
        photo_bytes = poster_path.read_bytes()
        if len(text) <= MAX_CAPTION_LENGTH:
            client.send_photo(
                chat_id,
                photo_bytes,
                filename=poster_path.name,
                caption=text,
                reply_markup=keyboard,
            )
            return
        short_caption = (
            f"{format_event_label(detail['event_number'])} — {persian_digits(detail['title'])}"
        )
        client.send_photo(
            chat_id,
            photo_bytes,
            filename=poster_path.name,
            caption=short_caption,
        )

    client.send_message(chat_id, text, reply_markup=keyboard)


def handle_events_update(
    session_factory: sessionmaker[Session],
    update: NormalizedUpdate,
    client: BotPlatformClient,
) -> bool:
    """Return True if the update was handled by open-event viewing flows."""
    if update.chat_id is None or update.from_user_id is None:
        return False

    chat_id = update.chat_id
    user_id = update.from_user_id
    platform = update.platform

    if update.kind == "message":
        text = (update.text or "").strip()
        if text in {"/hashti", "/events", "/event", BTN_EVENTS, LEGACY_BTN_EVENTS}:
            with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
                h.reset_to_idle()
            _send_events_list(
                session_factory, client, platform=platform, chat_id=chat_id, user_id=user_id
            )
            return True
        return False

    if update.kind != "callback_query":
        return False

    data = update.callback_data or ""
    if data == "ev:list":
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle()
        answer_callback_safely(client, update.callback_query_id)
        _send_events_list(
            session_factory, client, platform=platform, chat_id=chat_id, user_id=user_id
        )
        return True

    if data.startswith("cp:e:"):
        parts = data.split(":")
        if len(parts) != 4 or not parts[2].isdecimal() or not parts[3].isdecimal():
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True
        campaign_id = int(parts[2])
        event_id = int(parts[3])
        with session_factory() as session, session.begin():
            links = bot_repo.active_links_for_platform_user(session, platform, user_id)
            guest_link = next((link for link in links if link.actor_type == "guest"), None)
            if guest_link is not None and guest_link.guest_id is not None:
                record_campaign_bot_click(
                    session,
                    campaign_id=campaign_id,
                    guest_id=guest_link.guest_id,
                    platform=platform,
                )
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle()
        answer_callback_safely(client, update.callback_query_id)
        _send_event_detail(
            session_factory,
            client,
            platform=platform,
            chat_id=chat_id,
            user_id=user_id,
            event_id=event_id,
            campaign_id=campaign_id,
        )
        return True

    if data.startswith("ev:show:"):
        raw_id = data.split(":", 2)[2]
        if not raw_id.isdecimal():
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True
        event_id = int(raw_id)
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.reset_to_idle()
        answer_callback_safely(client, update.callback_query_id)
        _send_event_detail(
            session_factory,
            client,
            platform=platform,
            chat_id=chat_id,
            user_id=user_id,
            event_id=event_id,
        )
        return True

    return False
