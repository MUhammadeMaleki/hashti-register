"""Event survey link and per-registration channel options."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_db,
    get_settings,
    require_browser_origin,
    require_csrf,
    require_event_secretary,
)
from app.core.config import Settings
from app.models import Event
from app.schemas.event_messages import MessagePreviewRequest, MessageTemplates, SurveyLinkPatch
from app.services.auth import Actor
from app.services.event_messages import (
    SHARED_MESSAGE_TEMPLATES,
    confirm_message_batch,
    create_message_preview,
    get_message_batch,
    get_registration_message_history,
    message_options,
    update_survey_link,
)

router = APIRouter(prefix="/api/admin", tags=["event-messages"])


@router.get("/events/{event_id}/message-templates")
def get_message_templates(
    _: Actor = Depends(require_event_secretary),
) -> dict:
    return {**MessageTemplates().model_dump(), "shared": SHARED_MESSAGE_TEMPLATES}


@router.post(
    "/events/{event_id}/message-previews",
    status_code=201,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def post_message_preview(
    event_id: int,
    body: MessagePreviewRequest,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return create_message_preview(
        session, event_id=event_id, body=body, actor=actor, settings=settings
    )


@router.get("/events/{event_id}/survey-link")
def get_survey_link(
    event_id: int,
    _: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    event = session.get(Event, event_id)
    return {"survey_url": event.survey_url}


@router.patch(
    "/events/{event_id}/survey-link",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def patch_survey_link(
    event_id: int,
    body: SurveyLinkPatch,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return update_survey_link(session, event_id=event_id, body=body, actor=actor)


@router.get("/events/{event_id}/message-options")
def get_message_options(
    event_id: int,
    registration_ids: list[int] = Query(min_length=1, max_length=100),
    _: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return message_options(
        session,
        event_id=event_id,
        registration_ids=registration_ids,
        settings=settings,
    )


@router.post(
    "/events/{event_id}/message-batches/{batch_id}/confirm",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def post_confirm_message_batch(
    event_id: int,
    batch_id: int,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return confirm_message_batch(
        session, event_id=event_id, batch_id=batch_id, actor=actor, settings=settings
    )


@router.get("/events/{event_id}/message-batches/{batch_id}")
def read_message_batch(
    event_id: int,
    batch_id: int,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return get_message_batch(session, event_id=event_id, batch_id=batch_id, actor=actor)


@router.get("/events/{event_id}/registrations/{registration_id}/message-history")
def read_registration_message_history(
    event_id: int,
    registration_id: int,
    limit: int = Query(default=50, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    _: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return get_registration_message_history(
        session, event_id=event_id, registration_id=registration_id,
        limit=limit, offset=offset,
    )
