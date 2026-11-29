"""Shared-location management and projections."""

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import AuditLog, Location
from app.repositories import events as events_repo
from app.schemas.events import LocationBody
from app.services.auth import Actor


def log_change(
    session: Session,
    *,
    actor: Actor,
    action: str,
    entity_type: str,
    entity_id: int,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    events_repo.add(
        session,
        AuditLog(
            actor_type="user",
            actor_id=actor.id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            before_json=before,
            after_json=after,
        ),
    )


def location_view(session: Session, location: Location) -> dict:
    count = events_repo.location_event_count(session, location.id)
    return {
        "id": location.id,
        "title": location.title,
        "address": location.address,
        "map_link": location.map_link,
        "linked_event_count": count,
    }


def list_locations(session: Session, limit: int, offset: int) -> dict:
    total, rows = events_repo.location_list(session, limit, offset)
    return {
        "items": [location_view(session, row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def create_location(session: Session, body: LocationBody, actor: Actor) -> dict:
    with session.begin():
        location = Location(**body.model_dump())
        events_repo.add_location(session, location)
        events_repo.flush(session)
        log_change(
            session,
            actor=actor,
            action="location.created",
            entity_type="location",
            entity_id=location.id,
            after=body.model_dump(),
        )
        result = location_view(session, location)
    return result


def get_location(session: Session, location_id: int) -> dict:
    location = events_repo.get_location(session, location_id)
    if location is None:
        raise HTTPException(status_code=404, detail="location_not_found")
    return location_view(session, location)


def update_location(session: Session, location_id: int, body: LocationBody, actor: Actor) -> dict:
    with session.begin():
        location = events_repo.location_for_update(session, location_id)
        if location is None:
            raise HTTPException(status_code=404, detail="location_not_found")
        linked = events_repo.location_event_ids(session, location_id)
        if linked and actor.role != "super_admin":
            assigned = events_repo.assigned_event_ids(session, actor.id, linked)
            if assigned != linked:
                raise HTTPException(status_code=403, detail="forbidden")
        before = {key: getattr(location, key) for key in LocationBody.model_fields}
        for key, value in body.model_dump().items():
            setattr(location, key, value)
        log_change(
            session,
            actor=actor,
            action="location.updated",
            entity_type="location",
            entity_id=location.id,
            before=before,
            after=body.model_dump(),
        )
        events_repo.flush(session)
        result = location_view(session, location)
    return result


def delete_location(session: Session, location_id: int, actor: Actor) -> None:
    try:
        with session.begin():
            location = events_repo.location_for_update(session, location_id)
            if location is None:
                raise HTTPException(status_code=404, detail="location_not_found")
            if events_repo.location_event_ids(session, location_id):
                raise HTTPException(status_code=409, detail="location_has_events")
            snapshot = {
                "title": location.title,
                "address": location.address,
                "map_link": location.map_link,
            }
            events_repo.delete_location(session, location)
            log_change(
                session,
                actor=actor,
                action="location.deleted",
                entity_type="location",
                entity_id=location_id,
                before=snapshot,
            )
    except IntegrityError:
        raise HTTPException(status_code=409, detail="location_has_events") from None
