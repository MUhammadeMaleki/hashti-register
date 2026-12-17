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
from app.schemas.event_content import (
    ExecutiveReportUpdate,
    RelatedCreate,
    RelatedUpdate,
    ReportUpdate,
    VideoUpdate,
)
from app.schemas.events import CreateEvent, LocationBody, SecretariesBody, UpdateEvent
from app.services.auth import Actor
from app.services.event_content import (
    content_view,
    create_related,
    delete_gallery_image,
    delete_related,
    executive_report_view,
    update_executive_report,
    update_related,
    update_report,
    update_video,
)
from app.services.event_content_media import (
    delete_related_image,
    delete_video_image,
    upload_gallery_images,
    upload_related_image,
    upload_video_image,
)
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
    result = get_event(session, event_id)
    result["content"] = content_view(session, event_id)
    result["executive_report"] = executive_report_view(session, event_id)
    return result


@router.patch(
    "/events/{event_id}/executive-report",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def save_executive_report(
    event_id: int,
    body: ExecutiveReportUpdate,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return update_executive_report(session, event_id, body, actor)


@router.patch(
    "/events/{event_id}/content/report",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def save_report(
    event_id: int,
    body: ReportUpdate,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return update_report(session, event_id, body, actor)


@router.patch(
    "/events/{event_id}/content/video",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def save_video(
    event_id: int,
    body: VideoUpdate,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return update_video(session, event_id, body, actor)


@router.post(
    "/events/{event_id}/content/related",
    status_code=201,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def add_related(
    event_id: int,
    body: RelatedCreate,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return create_related(session, event_id, body, actor)


@router.patch(
    "/events/{event_id}/content/related/{item_id}",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def edit_related(
    event_id: int,
    item_id: int,
    body: RelatedUpdate,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return update_related(session, event_id, item_id, body, actor)


@router.delete(
    "/events/{event_id}/content/related/{item_id}",
    status_code=204,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def remove_related(
    event_id: int,
    item_id: int,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> None:
    delete_related(session, event_id, item_id, actor)


@router.delete(
    "/events/{event_id}/content/gallery/{image_id}",
    status_code=204,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def remove_gallery_image(
    event_id: int,
    image_id: int,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> None:
    delete_gallery_image(session, event_id, image_id, actor)


@router.post(
    "/events/{event_id}/content/video-image",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def save_video_image(
    event_id: int,
    image: UploadFile = File(...),
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return upload_video_image(session, event_id, image, actor)


@router.delete(
    "/events/{event_id}/content/video-image",
    status_code=204,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def remove_video_image(
    event_id: int,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> None:
    delete_video_image(session, event_id, actor)


@router.post(
    "/events/{event_id}/content/gallery",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def add_gallery_images(
    event_id: int,
    images: list[UploadFile] = File(...),
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> list[dict]:
    return upload_gallery_images(session, event_id, images, actor)


@router.post(
    "/events/{event_id}/content/related/{item_id}/image",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def save_related_image(
    event_id: int,
    item_id: int,
    image: UploadFile = File(...),
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return upload_related_image(session, event_id, item_id, image, actor)


@router.delete(
    "/events/{event_id}/content/related/{item_id}/image",
    status_code=204,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def remove_related_image(
    event_id: int,
    item_id: int,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> None:
    delete_related_image(session, event_id, item_id, actor)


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
