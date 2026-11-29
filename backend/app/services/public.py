"""Public catalogue projections without personal guest data."""

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Event
from app.repositories import events as events_repo
from app.services.events import POSTER_DIR


def public_stats(session: Session) -> dict:
    cafe_count, guest_count, event_count = events_repo.public_stats(session)
    return {"cafe_count": cafe_count, "guest_count": guest_count, "event_count": event_count}


def public_event(session: Session, event: Event) -> dict:
    location = events_repo.get_location(session, event.location_id) if event.location_id else None
    return {
        "id": event.id,
        "event_number": event.event_number,
        "title": event.title,
        "poster_url": f"/api/public/events/{event.id}/poster" if event.poster_path else None,
        "description": event.description,
        "event_date": event.event_date,
        "start_time": event.start_time,
        "time_text": event.time_text,
        "time_mode": event.time_mode,
        "location_mode": event.location_mode,
        "location_text": event.location_text,
        "location": (
            {
                "title": location.title,
                "address": location.address,
                "map_link": location.map_link,
            }
            if location and event.location_mode == "exact"
            else None
        ),
        "hosts": event.hosts,
        "entry_fee": event.entry_fee,
        "public_note": event.public_note,
        "registration_status": event.registration_status,
    }


def list_public_events(session: Session, period: str, limit: int, offset: int) -> dict:
    now = datetime.now(ZoneInfo("Asia/Tehran"))
    total, rows = events_repo.public_event_list(
        session,
        period=period,
        limit=limit,
        offset=offset,
        today=now.date(),
        current_time=now.time().replace(tzinfo=None),
    )
    return {
        "items": [public_event(session, event) for event in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def get_public_event(session: Session, event_id: int) -> dict:
    event = events_repo.active_event(session, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="event_not_found")
    return public_event(session, event)


def get_public_poster(session: Session, event_id: int) -> Path:
    event = events_repo.active_event(session, event_id)
    if event is None or not event.poster_path:
        raise HTTPException(status_code=404, detail="poster_not_found")
    path = POSTER_DIR / event.poster_path
    if path.name != event.poster_path or not path.is_file():
        raise HTTPException(status_code=404, detail="poster_not_found")
    return path


def get_public_settings(session: Session) -> dict:
    values = events_repo.public_settings(session)
    public_keys = {
        "organization_name",
        "telegram_support_link",
        "bale_support_link",
        "support_phone",
        "card_number",
        "account_holder",
    }
    return {
        key: next((row.value for row in values if row.key == key), None)
        for key in sorted(public_keys)
    }
