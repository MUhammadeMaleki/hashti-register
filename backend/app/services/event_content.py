"""Independent, authorized post-event content updates."""

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import EventContent, EventGalleryImage, EventRelatedContent
from app.repositories import events as events_repo
from app.schemas.event_content import (
    EXECUTIVE_REPORT_KEYS,
    LEGACY_EXECUTIVE_QUALITY_MAP,
    ExecutiveReportUpdate,
    RelatedCreate,
    RelatedUpdate,
    ReportUpdate,
    VideoUpdate,
)
from app.services.auth import Actor
from app.services.locations import log_change


def _event_for_write(session: Session, event_id: int) -> None:
    event = events_repo.event_for_update(session, event_id)
    if event is None:
        raise HTTPException(404, "event_not_found")
    if event.is_cancelled:
        raise HTTPException(409, "event_cancelled")


def _content(session: Session, event_id: int) -> EventContent:
    content = session.get(EventContent, event_id)
    if content is None:
        content = EventContent(event_id=event_id)
        session.add(content)
    return content


def content_view(session: Session, event_id: int) -> dict:
    content = session.get(EventContent, event_id)
    images = session.scalars(
        select(EventGalleryImage)
        .where(EventGalleryImage.event_id == event_id)
        .order_by(EventGalleryImage.display_order, EventGalleryImage.id)
    ).all()
    related = session.scalars(
        select(EventRelatedContent)
        .where(EventRelatedContent.event_id == event_id)
        .order_by(EventRelatedContent.display_order, EventRelatedContent.id)
    ).all()
    return {
        "report": {
            "title": content.report_title if content else None,
            "document": content.report_document if content else None,
            "audio_url": content.audio_url if content else None,
        },
        "video": {
            "title": content.video_title if content else None,
            "summary": content.video_summary if content else None,
            "duration_seconds": content.video_duration_seconds if content else None,
            "url": content.video_url if content else None,
            "image_url": (
                f"/api/public/events/{event_id}/content/video-image"
                if content and content.video_image_path
                else None
            ),
        },
        "gallery": [
            {
                "id": image.id,
                "image_url": f"/api/public/events/{event_id}/content/gallery/{image.id}",
            }
            for image in images
        ],
        "related": [
            {
                "id": item.id,
                "title": item.title,
                "summary": item.summary,
                "url": item.url,
                "image_url": (
                    f"/api/public/events/{event_id}/content/related/{item.id}/image"
                    if item.image_path
                    else None
                ),
            }
            for item in related
        ],
    }


def update_report(session: Session, event_id: int, body: ReportUpdate, actor: Actor) -> dict:
    changes = body.model_dump(exclude_unset=True)
    with session.begin():
        _event_for_write(session, event_id)
        content = _content(session, event_id)
        if "title" in changes:
            content.report_title = changes["title"]
        if "document" in changes:
            content.report_document = (
                changes["document"]
                if changes["document"] and changes["document"]["blocks"]
                else None
            )
        if "audio_url" in changes:
            content.audio_url = changes["audio_url"]
        log_change(
            session,
            actor=actor,
            action="event.report_updated",
            entity_type="event",
            entity_id=event_id,
            after={"fields": sorted(changes)},
        )
    return content_view(session, event_id)["report"]


def _normalize_executive_report(raw: dict | None) -> dict | None:
    if raw is None:
        return None
    normalized: dict[str, dict[str, str | None]] = {}
    for key in EXECUTIVE_REPORT_KEYS:
        item = raw.get(key) if isinstance(raw.get(key), dict) else {}
        text = item.get("text")
        quality = item.get("quality")
        if isinstance(quality, str):
            quality = LEGACY_EXECUTIVE_QUALITY_MAP.get(quality, quality)
        normalized[key] = {
            "text": text if isinstance(text, str) else "",
            "quality": quality if isinstance(quality, str) else None,
        }
    return normalized


def executive_report_view(session: Session, event_id: int) -> dict | None:
    content = session.get(EventContent, event_id)
    return _normalize_executive_report(content.executive_report if content else None)


def update_executive_report(
    session: Session, event_id: int, body: ExecutiveReportUpdate, actor: Actor
) -> dict:
    report = body.model_dump()
    with session.begin():
        _event_for_write(session, event_id)
        _content(session, event_id).executive_report = report
        log_change(
            session, actor=actor, action="event.executive_report_updated",
            entity_type="event", entity_id=event_id,
            after={"fields": list(report)},
        )
    return report


def update_video(session: Session, event_id: int, body: VideoUpdate, actor: Actor) -> dict:
    changes = body.model_dump(exclude_unset=True)
    names = {
        "title": "video_title",
        "summary": "video_summary",
        "duration_seconds": "video_duration_seconds",
        "url": "video_url",
    }
    with session.begin():
        _event_for_write(session, event_id)
        content = _content(session, event_id)
        for key, value in changes.items():
            setattr(content, names[key], value)
        log_change(
            session,
            actor=actor,
            action="event.video_updated",
            entity_type="event",
            entity_id=event_id,
            after={"fields": sorted(changes)},
        )
    return content_view(session, event_id)["video"]


def create_related(session: Session, event_id: int, body: RelatedCreate, actor: Actor) -> dict:
    with session.begin():
        _event_for_write(session, event_id)
        order = session.scalar(
            select(func.coalesce(func.max(EventRelatedContent.display_order), 0)).where(
                EventRelatedContent.event_id == event_id
            )
        )
        item = EventRelatedContent(event_id=event_id, display_order=order + 1, **body.model_dump())
        session.add(item)
        session.flush()
        item_id = item.id
        log_change(
            session,
            actor=actor,
            action="event.related_created",
            entity_type="event",
            entity_id=event_id,
            after={"related_id": item_id},
        )
    return next(row for row in content_view(session, event_id)["related"] if row["id"] == item_id)


def update_related(
    session: Session, event_id: int, item_id: int, body: RelatedUpdate, actor: Actor
) -> dict:
    changes = body.model_dump(exclude_unset=True)
    with session.begin():
        _event_for_write(session, event_id)
        item = session.get(EventRelatedContent, item_id)
        if item is None or item.event_id != event_id:
            raise HTTPException(404, "related_not_found")
        for key, value in changes.items():
            setattr(item, key, value)
        log_change(
            session,
            actor=actor,
            action="event.related_updated",
            entity_type="event",
            entity_id=event_id,
            after={"related_id": item_id, "fields": sorted(changes)},
        )
    return next(row for row in content_view(session, event_id)["related"] if row["id"] == item_id)


def delete_related(session: Session, event_id: int, item_id: int, actor: Actor) -> None:
    from app.services.event_content_media import _unlink_if_unused

    with session.begin():
        _event_for_write(session, event_id)
        item = session.get(EventRelatedContent, item_id)
        if item is None or item.event_id != event_id:
            raise HTTPException(404, "related_not_found")
        image_path = item.image_path
        session.delete(item)
        log_change(
            session,
            actor=actor,
            action="event.related_deleted",
            entity_type="event",
            entity_id=event_id,
            before={"related_id": item_id},
        )
    _unlink_if_unused(session, event_id, image_path)


def delete_gallery_image(session: Session, event_id: int, image_id: int, actor: Actor) -> None:
    from app.services.event_content_media import _unlink_if_unused

    with session.begin():
        _event_for_write(session, event_id)
        image = session.get(EventGalleryImage, image_id)
        if image is None or image.event_id != event_id:
            raise HTTPException(404, "gallery_image_not_found")
        image_path = image.image_path
        session.delete(image)
        log_change(
            session,
            actor=actor,
            action="event.gallery_image_deleted",
            entity_type="event",
            entity_id=event_id,
            before={"image_id": image_id},
        )
    _unlink_if_unused(session, event_id, image_path)
