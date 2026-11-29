from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_db,
    require_active_admin,
    require_browser_origin,
    require_csrf,
    require_event_secretary,
)
from app.schemas.events import CreateEvent, LocationBody, SecretariesBody, UpdateEvent
from app.services.auth import Actor
from app.services.events import (
    create_event,
    delete_event,
    get_event,
    list_active_secretaries,
    list_events,
    next_event_number,
    replace_event_secretaries,
    update_event,
    upload_event_poster,
)
from app.services.locations import (
    create_location,
    delete_location,
    get_location,
    list_locations,
    update_location,
)

router = APIRouter(prefix="/api/admin", tags=["events"])


@router.get("/secretaries")
def secretaries(
    _: Actor = Depends(require_active_admin), session: Session = Depends(get_db)
) -> list[dict]:
    return list_active_secretaries(session)


@router.get("/events/next-number")
def suggested_event_number(
    _: Actor = Depends(require_active_admin), session: Session = Depends(get_db)
) -> dict:
    return next_event_number(session)


@router.get("/events")
def events(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    cancelled: bool | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    period: Literal["all", "upcoming", "archive", "cancelled"] = "all",
    registration_status: Literal["open", "closed"] | None = None,
    q: str = Query(default="", max_length=100),
    _: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return list_events(
        session,
        limit=limit,
        offset=offset,
        cancelled=cancelled,
        date_from=date_from,
        date_to=date_to,
        period=period,
        registration_status=registration_status,
        q=q,
    )


@router.get("/events/{event_id}")
def event_detail(
    event_id: int, _: Actor = Depends(require_active_admin), session: Session = Depends(get_db)
) -> dict:
    return get_event(session, event_id)


@router.post(
    "/events",
    status_code=201,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def create(
    body: CreateEvent,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return create_event(session, body, actor)


@router.post(
    "/events/{event_id}/poster",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def upload_poster(
    event_id: int,
    poster: UploadFile = File(...),
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return upload_event_poster(session, event_id, poster, actor)


@router.patch(
    "/events/{event_id}", dependencies=[Depends(require_browser_origin), Depends(require_csrf)]
)
def update(
    event_id: int,
    body: UpdateEvent,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return update_event(session, event_id, body, actor)


@router.put(
    "/events/{event_id}/secretaries",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def replace_secretaries(
    event_id: int,
    body: SecretariesBody,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return replace_event_secretaries(session, event_id, body, actor)


@router.delete(
    "/events/{event_id}",
    status_code=204,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def delete(
    event_id: int,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> None:
    delete_event(session, event_id, actor)


@router.get("/locations")
def locations(
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return list_locations(session, limit, offset)


@router.post(
    "/locations",
    status_code=201,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def create_new_location(
    body: LocationBody,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return create_location(session, body, actor)


@router.get("/locations/{location_id}")
def location_detail(
    location_id: int, _: Actor = Depends(require_active_admin), session: Session = Depends(get_db)
) -> dict:
    return get_location(session, location_id)


@router.patch(
    "/locations/{location_id}",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def update_existing_location(
    location_id: int,
    body: LocationBody,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return update_location(session, location_id, body, actor)


@router.delete(
    "/locations/{location_id}",
    status_code=204,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def delete_existing_location(
    location_id: int,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> None:
    delete_location(session, location_id, actor)
