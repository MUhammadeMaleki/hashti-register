from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, require_browser_origin
from app.bot.dispatcher import schedule_outbox_dispatch
from app.schemas.registrations import GroupBody
from app.services.public import (
    get_public_event,
    get_public_poster,
    get_public_settings,
    list_public_events,
    public_stats,
)
from app.services.registrations import register_public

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
    "/events/{event_id}/register", dependencies=[Depends(require_browser_origin)]
)
def register(
    event_id: int,
    body: GroupBody,
    request: Request,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_db),
) -> dict:
    result = register_public(session, event_id, body)
    schedule_outbox_dispatch(background_tasks, request)
    return result
