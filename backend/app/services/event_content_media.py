"""Validated image storage and retrieval for public post-event content."""

import re
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.storage import uploads_root
from app.models import EventContent, EventGalleryImage, EventRelatedContent
from app.repositories import events as events_repo
from app.services.auth import Actor
from app.services.event_content import _content, _event_for_write, content_view
from app.services.events import MAX_POSTER_BYTES, MAX_POSTER_PIXELS, POSTER_MIMES
from app.services.locations import log_change

CONTENT_DIR = uploads_root() / "event-content"
MAX_BATCH_BYTES = 50 * 1024 * 1024
SAFE_NAME = re.compile(r"[0-9a-f]{32}\.jpg\Z")


def _image_bytes(file: UploadFile) -> tuple[bytes, str]:
    allowed = POSTER_MIMES.get(file.content_type or "")
    if allowed is None:
        raise HTTPException(422, "invalid_content_image_type")
    raw = file.file.read(MAX_POSTER_BYTES + 1)
    if not raw or len(raw) > MAX_POSTER_BYTES:
        raise HTTPException(422, "invalid_content_image_size")
    try:
        with Image.open(BytesIO(raw)) as source:
            if source.format not in allowed or source.width * source.height > MAX_POSTER_PIXELS:
                raise HTTPException(422, "invalid_content_image")
            source.load()
            image = ImageOps.exif_transpose(source).convert("RGB")
            if image.width > 5000 or image.height > 5000:
                raise HTTPException(422, "invalid_content_image")
            image.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
            output = BytesIO()
            image.save(output, format="JPEG", quality=88, optimize=True)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422, "invalid_content_image") from None
    return output.getvalue(), sha256(raw).hexdigest()


def _stored_path(event_id: int, name: str) -> Path:
    if not SAFE_NAME.fullmatch(name):
        raise HTTPException(404, "content_image_not_found")
    return CONTENT_DIR / str(event_id) / name


def _save(event_id: int, data: bytes) -> tuple[str, Path]:
    name = f"{uuid4().hex}.jpg"
    path = _stored_path(event_id, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return name, path


def _unlink_if_unused(session: Session, event_id: int, name: str | None) -> None:
    if not name:
        return
    refs = session.scalar(
        select(func.count())
        .select_from(EventContent)
        .where(EventContent.event_id == event_id, EventContent.video_image_path == name)
    )
    refs += session.scalar(
        select(func.count())
        .select_from(EventGalleryImage)
        .where(EventGalleryImage.event_id == event_id, EventGalleryImage.image_path == name)
    )
    refs += session.scalar(
        select(func.count())
        .select_from(EventRelatedContent)
        .where(EventRelatedContent.event_id == event_id, EventRelatedContent.image_path == name)
    )
    if not refs:
        _stored_path(event_id, name).unlink(missing_ok=True)


def upload_video_image(session: Session, event_id: int, file: UploadFile, actor: Actor) -> dict:
    data, _ = _image_bytes(file)
    path = None
    previous = None
    try:
        with session.begin():
            _event_for_write(session, event_id)
            content = _content(session, event_id)
            previous = content.video_image_path
            name, path = _save(event_id, data)
            content.video_image_path = name
            log_change(
                session,
                actor=actor,
                action="event.video_image_updated",
                entity_type="event",
                entity_id=event_id,
            )
    except Exception:
        if path:
            path.unlink(missing_ok=True)
        raise
    _unlink_if_unused(session, event_id, previous)
    return content_view(session, event_id)["video"]


def delete_video_image(session: Session, event_id: int, actor: Actor) -> None:
    with session.begin():
        _event_for_write(session, event_id)
        content = session.get(EventContent, event_id)
        previous = content.video_image_path if content else None
        if content:
            content.video_image_path = None
        log_change(
            session,
            actor=actor,
            action="event.video_image_deleted",
            entity_type="event",
            entity_id=event_id,
        )
    _unlink_if_unused(session, event_id, previous)


def upload_related_image(
    session: Session, event_id: int, item_id: int, file: UploadFile, actor: Actor
) -> dict:
    data, _ = _image_bytes(file)
    path = None
    previous = None
    try:
        with session.begin():
            _event_for_write(session, event_id)
            item = session.get(EventRelatedContent, item_id)
            if item is None or item.event_id != event_id:
                raise HTTPException(404, "related_not_found")
            previous = item.image_path
            name, path = _save(event_id, data)
            item.image_path = name
            log_change(
                session,
                actor=actor,
                action="event.related_image_updated",
                entity_type="event",
                entity_id=event_id,
                after={"related_id": item_id},
            )
    except Exception:
        if path:
            path.unlink(missing_ok=True)
        raise
    _unlink_if_unused(session, event_id, previous)
    return next(row for row in content_view(session, event_id)["related"] if row["id"] == item_id)


def delete_related_image(session: Session, event_id: int, item_id: int, actor: Actor) -> None:
    with session.begin():
        _event_for_write(session, event_id)
        item = session.get(EventRelatedContent, item_id)
        if item is None or item.event_id != event_id:
            raise HTTPException(404, "related_not_found")
        previous = item.image_path
        item.image_path = None
        log_change(
            session,
            actor=actor,
            action="event.related_image_deleted",
            entity_type="event",
            entity_id=event_id,
            before={"related_id": item_id},
        )
    _unlink_if_unused(session, event_id, previous)


def upload_gallery_images(
    session: Session, event_id: int, files: list[UploadFile], actor: Actor
) -> list[dict]:
    if not files:
        raise HTTPException(422, "content_images_required")
    prepared = [_image_bytes(file) for file in files]
    if sum(len(data) for data, _ in prepared) > MAX_BATCH_BYTES:
        raise HTTPException(422, "content_image_batch_too_large")
    written: list[Path] = []
    try:
        with session.begin():
            _event_for_write(session, event_id)
            order = session.scalar(
                select(func.coalesce(func.max(EventGalleryImage.display_order), 0)).where(
                    EventGalleryImage.event_id == event_id
                )
            )
            existing = {
                row.image_sha256: row
                for row in session.scalars(
                    select(EventGalleryImage).where(EventGalleryImage.event_id == event_id)
                )
                if row.image_sha256
            }
            for data, digest in prepared:
                if digest in existing:
                    continue
                name, path = _save(event_id, data)
                written.append(path)
                order += 1
                row = EventGalleryImage(
                    event_id=event_id, image_path=name, image_sha256=digest, display_order=order
                )
                session.add(row)
                existing[digest] = row
            if written:
                log_change(
                    session,
                    actor=actor,
                    action="event.gallery_images_added",
                    entity_type="event",
                    entity_id=event_id,
                    after={"count": len(written)},
                )
    except Exception:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return content_view(session, event_id)["gallery"]


def public_image(session: Session, event_id: int, kind: str, item_id: int | None = None) -> Path:
    if events_repo.active_event(session, event_id) is None:
        raise HTTPException(404, "event_not_found")
    if kind == "video":
        content = session.get(EventContent, event_id)
        name = content.video_image_path if content else None
    elif kind == "gallery" and item_id is not None:
        image = session.get(EventGalleryImage, item_id)
        name = image.image_path if image and image.event_id == event_id else None
    elif kind == "related" and item_id is not None:
        item = session.get(EventRelatedContent, item_id)
        name = item.image_path if item and item.event_id == event_id else None
    else:
        name = None
    if not name:
        raise HTTPException(404, "content_image_not_found")
    path = _stored_path(event_id, name)
    if not path.is_file():
        raise HTTPException(404, "content_image_not_found")
    return path
