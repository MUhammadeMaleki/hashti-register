from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, require_browser_origin, require_csrf, require_guest_context
from app.bot.dispatcher import schedule_outbox_dispatch
from app.schemas.registrations import WebRegistrationBody
from app.services.actor import GuestActorContext
from app.services.public import (
    get_public_event,
    get_public_poster,
    get_public_settings,
    list_public_events,
    public_stats,
)
from app.services.registrations import register_web

router = APIRouter(prefix="/api/public", tags=["public"])
registration_router = APIRouter(prefix="/api/public", tags=["registrations"])


@router.get("/stats")
def stats(session: Session = Depends(get_db)) -> dict:
    return public_stats(session)


@router.get("/events")
def public_events(
    period: str = Query(default="upcoming", pattern="^(upcoming|archive)$"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
) -> dict:
    return list_public_events(session, period, limit, offset)


@router.get("/events/{event_id}")
def public_event_detail(event_id: int, session: Session = Depends(get_db)) -> dict:
    return get_public_event(session, event_id)


@router.get("/events/{event_id}/poster")
def public_poster(event_id: int, session: Session = Depends(get_db)) -> FileResponse:
    return FileResponse(
        get_public_poster(session, event_id),
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/settings/public")
def public_settings(session: Session = Depends(get_db)) -> dict:
    return get_public_settings(session)


@registration_router.post(
    "/events/{event_id}/register",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def register(
    event_id: int,
    body: WebRegistrationBody,
    request: Request,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_db),
    context: GuestActorContext = Depends(require_guest_context),
) -> dict:
    result = register_web(session, event_id, body, context)
    schedule_outbox_dispatch(background_tasks, request)
    return result
