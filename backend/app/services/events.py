"""Event management and poster processing, guarded by assignment."""

from datetime import datetime
from io import BytesIO
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.storage import uploads_root
from app.models import Event
from app.repositories import events as events_repo
from app.repositories import users as users_repo
from app.schemas.events import EVENT_FIELDS, NON_NULLABLE, CreateEvent, SecretariesBody, UpdateEvent
from app.services.auth import Actor
from app.services.event_numbers import is_archived, lock_numbers, next_number, release_and_compact
from app.services.locations import location_view, log_change

POSTER_DIR = uploads_root() / "posters"
MAX_POSTER_BYTES = 5 * 1024 * 1024
MAX_POSTER_PIXELS = 20_000_000
POSTER_MIMES = {
    "image/jpeg": {"JPEG"},
    "image/png": {"PNG"},
    "image/webp": {"WEBP"},
    "image/heic": {"HEIF"},
    "image/heif": {"HEIF"},
}
register_heif_opener()


def event_view(session: Session, event: Event) -> dict:
    location = events_repo.get_location(session, event.location_id) if event.location_id else None
    secretaries = events_repo.secretaries(session, event.id)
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
        "location_id": event.location_id,
        "location_mode": event.location_mode,
        "location_text": event.location_text,
        "location": location_view(session, location) if location else None,
        "hosts": event.hosts,
        "entry_fee": event.entry_fee,
        "capacity": event.capacity,
        "public_note": event.public_note,
        "registration_status": event.registration_status,
        "is_cancelled": event.is_cancelled,
        "secretaries": [
            {"id": user_id, "full_name": name, "is_active": active}
            for user_id, name, active in secretaries
        ],
        "created_at": event.created_at,
        "updated_at": event.updated_at,
    }


def validate_event(session: Session, data: dict) -> None:
    if data["time_mode"] == "exact":
        if not data.get("event_date") or not data.get("start_time"):
            raise HTTPException(status_code=422, detail="exact_time_incomplete")
    elif data["time_mode"] == "approximate":
        if not data.get("time_text") or not data["time_text"].strip():
            raise HTTPException(status_code=422, detail="approximate_time_incomplete")
    if data["location_mode"] == "exact":
        if not data.get("location_id"):
            raise HTTPException(status_code=422, detail="exact_location_incomplete")
    elif data["location_mode"] == "approximate":
        if not data.get("location_text") or not data["location_text"].strip():
            raise HTTPException(status_code=422, detail="approximate_location_incomplete")
    if (
        data.get("location_id") is not None
        and events_repo.get_location(session, data["location_id"]) is None
    ):
        raise HTTPException(status_code=422, detail="location_not_found")


def active_secretaries(session: Session, ids: set[int]) -> None:
    if not ids:
        raise HTTPException(status_code=422, detail="secretary_required")
    found = users_repo.active_secretary_ids(session, ids)
    if found != ids:
        raise HTTPException(status_code=422, detail="inactive_or_invalid_secretary")


def list_active_secretaries(session: Session) -> list[dict]:
    return [
        {"id": user.id, "full_name": user.full_name}
        for user in users_repo.active_secretaries(session)
    ]


def next_event_number(session: Session) -> dict:
    return {"suggested_number": next_number(session)}


def list_events(
    session: Session,
    *,
    limit: int,
    offset: int,
    cancelled: bool | None,
    date_from,
    date_to,
    period: str,
    registration_status: str | None,
    q: str,
) -> dict:
    now = datetime.now(ZoneInfo("Asia/Tehran"))
    filters = events_repo.event_filters(
        cancelled=cancelled,
        date_from=date_from,
        date_to=date_to,
        period=period,
        registration_status=registration_status,
        q=q,
        today=now.date(),
        current_time=now.time().replace(tzinfo=None),
    )
    total, rows = events_repo.event_list(session, filters, limit, offset)
    return {
        "items": [event_view(session, row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def get_event(session: Session, event_id: int) -> dict:
    event = events_repo.get_event(session, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="event_not_found")
    return event_view(session, event)


def create_event(session: Session, body: CreateEvent, actor: Actor) -> dict:
    data = body.model_dump(exclude={"secretary_ids"})
    ids = set(body.secretary_ids)
    if actor.role == "secretary":
        ids.add(actor.id)
    try:
        with session.begin():
            lock_numbers(session)
            active_secretaries(session, ids)
            validate_event(session, data)
            event = Event(**data)
            events_repo.add_event(session, event)
            events_repo.flush(session)
            events_repo.add_secretaries(session, event.id, ids)
            log_change(
                session,
                actor=actor,
                action="event.created",
                entity_type="event",
                entity_id=event.id,
                after={"event_number": event.event_number},
            )
            events_repo.flush(session)
            result = event_view(session, event)
    except IntegrityError:
        raise HTTPException(status_code=409, detail="event_number_exists") from None
    return result


def upload_event_poster(session: Session, event_id: int, poster: UploadFile, actor: Actor) -> dict:
    allowed = POSTER_MIMES.get(poster.content_type or "")
    if allowed is None:
        raise HTTPException(status_code=422, detail="invalid_poster_type")
    data = poster.file.read(MAX_POSTER_BYTES + 1)
    if not data or len(data) > MAX_POSTER_BYTES:
        raise HTTPException(status_code=422, detail="invalid_poster_size")
    try:
        with Image.open(BytesIO(data)) as source:
            if source.format not in allowed or source.width * source.height > MAX_POSTER_PIXELS:
                raise HTTPException(status_code=422, detail="invalid_poster_image")
            source.load()
            image = ImageOps.exif_transpose(source).convert("RGB")
            if image.width > 5000 or image.height > 5000:
                raise HTTPException(status_code=422, detail="invalid_poster_dimensions")
            preview = BytesIO()
            image.save(preview, format="JPEG", quality=88, optimize=True)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(status_code=422, detail="invalid_poster_image") from None

    poster_id = uuid4().hex
    preview_name = f"{poster_id}.jpg"
    preview_path = POSTER_DIR / preview_name
    original_path = POSTER_DIR / f"{poster_id}.original"
    POSTER_DIR.mkdir(parents=True, exist_ok=True)
    try:
        with session.begin():
            event = events_repo.event_for_update(session, event_id)
            if event is None:
                raise HTTPException(status_code=404, detail="event_not_found")
            if event.is_cancelled:
                raise HTTPException(status_code=409, detail="event_cancelled")
            preview_path.write_bytes(preview.getvalue())
            original_path.write_bytes(data)
            before = {"poster_path": event.poster_path}
            event.poster_path = preview_name
            log_change(
                session,
                actor=actor,
                action="event.poster_updated",
                entity_type="event",
                entity_id=event.id,
                before=before,
                after={"poster_path": preview_name},
            )
            events_repo.flush(session)
            result = event_view(session, event)
    except Exception:
        preview_path.unlink(missing_ok=True)
        original_path.unlink(missing_ok=True)
        raise
    return result


def update_event(session: Session, event_id: int, body: UpdateEvent, actor: Actor) -> dict:
    changes = body.model_dump(exclude_unset=True)
    if not changes or any(changes.get(field) is None for field in NON_NULLABLE if field in changes):
        raise HTTPException(status_code=422, detail="invalid_update")
    try:
        with session.begin():
            lock_numbers(session)
            event = events_repo.event_for_update(session, event_id)
            if event is None:
                raise HTTPException(status_code=404, detail="event_not_found")
            if event.is_cancelled:
                raise HTTPException(status_code=409, detail="event_cancelled")
            if (
                "event_number" in changes
                and changes["event_number"] != event.event_number
                and is_archived(event)
            ):
                raise HTTPException(status_code=409, detail="event_number_archived")
            changing_fee = "entry_fee" in changes and changes["entry_fee"] != event.entry_fee
            has_registration = events_repo.event_has_registrations(session, event_id)
            if changing_fee and has_registration:
                raise HTTPException(status_code=409, detail="entry_fee_has_registrations")
            merged = {key: getattr(event, key) for key in EVENT_FIELDS}
            merged.update(changes)
            validate_event(session, merged)
            before = {key: str(getattr(event, key)) for key in changes}
            for key, value in changes.items():
                setattr(event, key, value)
            log_change(
                session,
                actor=actor,
                action="event.updated",
                entity_type="event",
                entity_id=event.id,
                before=before,
                after={key: str(value) for key, value in changes.items()},
            )
            events_repo.flush(session)
            result = event_view(session, event)
    except IntegrityError:
        raise HTTPException(status_code=409, detail="event_number_exists") from None
    return result


def replace_event_secretaries(
    session: Session, event_id: int, body: SecretariesBody, actor: Actor
) -> dict:
    ids = set(body.user_ids)
    with session.begin():
        event = events_repo.event_for_update(session, event_id)
        active_secretaries(session, ids)
        old = events_repo.event_secretary_ids(session, event_id)
        inactive_historical = events_repo.inactive_historical_secretary_ids(session, event_id)
        preserved = ids | inactive_historical
        events_repo.replace_secretaries(session, event_id, preserved, old)
        log_change(
            session,
            actor=actor,
            action="event.secretaries_updated",
            entity_type="event",
            entity_id=event_id,
            before={"user_ids": sorted(old)},
            after={"user_ids": sorted(preserved)},
        )
        events_repo.flush(session)
        result = event_view(session, event)
    return result


def delete_event(session: Session, event_id: int, actor: Actor) -> None:
    try:
        with session.begin():
            lock_numbers(session)
            event = events_repo.event_for_update(session, event_id)
            has_registration = events_repo.event_has_registrations(session, event_id)
            has_payment = events_repo.event_has_payments(session, event_id)
            if has_registration or has_payment:
                raise HTTPException(status_code=409, detail="event_has_history")
            snapshot = {
                "event_number": event.event_number,
                "title": event.title,
                "event_date": str(event.event_date),
                "location_id": event.location_id,
            }
            release_and_compact(session, event, actor_id=actor.id)
            events_repo.delete_secretaries(session, event_id)
            events_repo.delete_event(session, event)
            events_repo.flush(session)
            log_change(
                session,
                actor=actor,
                action="event.deleted",
                entity_type="event",
                entity_id=event_id,
                before=snapshot,
            )
    except IntegrityError:
        raise HTTPException(status_code=409, detail="event_has_history") from None
