"""Public and administrative event registration without financial side effects."""

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import AuditLog, Guest, Registration, Wallet
from app.repositories import events as events_repo
from app.repositories import guests as guests_repo
from app.repositories import registrations as registrations_repo
from app.schemas.registrations import AdminRegistration, GroupBody, Member
from app.services.auth import Actor
from app.services.guests import normalize_phone


def register_one(
    session: Session,
    event_id: int,
    *,
    member: Member | None = None,
    guest_id: int | None = None,
    actor: Actor | None = None,
) -> int:
    if guest_id is None:
        if member is None or not member.first_name.strip() or not member.last_name.strip():
            raise HTTPException(status_code=422, detail="invalid_registration")
        if len(member.first_name.strip()) > 100 or len(member.last_name.strip()) > 100:
            raise HTTPException(status_code=422, detail="invalid_registration")
        try:
            phone = normalize_phone(member.phone)
        except ValueError:
            raise HTTPException(status_code=422, detail="invalid_phone") from None
    for attempt in range(2):
        try:
            with session.begin():
                event = events_repo.event_for_update(session, event_id)
                if event is None or (actor is None and event.is_cancelled):
                    raise HTTPException(status_code=404, detail="event_not_found")
                if event.is_cancelled:
                    raise HTTPException(status_code=409, detail="event_cancelled")
                if event.registration_status != "open":
                    raise HTTPException(status_code=409, detail="registration_closed")
                if guest_id is not None:
                    guest = guests_repo.get_guest(session, guest_id)
                    if guest is None:
                        raise HTTPException(status_code=404, detail="guest_not_found")
                else:
                    guest = guests_repo.guest_by_phone(session, phone)
                    if guest is None:
                        guest = Guest(
                            first_name=member.first_name.strip(),
                            last_name=member.last_name.strip(),
                            phone=phone,
                        )
                        guests_repo.add(session, guest)
                        guests_repo.flush(session)
                        guests_repo.add(session, Wallet(guest_id=guest.id, balance=0))
                if registrations_repo.registration_exists(session, event_id, guest.id):
                    raise HTTPException(status_code=409, detail="already_registered")
                registration = Registration(
                    event_id=event_id,
                    guest_id=guest.id,
                    status="active",
                    attendance="pending",
                    source="admin" if actor else "public",
                )
                registrations_repo.add(session, registration)
                registrations_repo.flush(session)
                registrations_repo.add(
                    session,
                    AuditLog(
                        actor_type="user" if actor else "system",
                        actor_id=actor.id if actor else None,
                        action="registration.created",
                        entity_type="registration",
                        entity_id=registration.id,
                        after_json={
                            "event_id": event_id,
                            "guest_id": guest.id,
                            "source": registration.source,
                        },
                    ),
                )
                result = registration.id
            return result
        except IntegrityError:
            session.rollback()
            if attempt == 1:
                raise HTTPException(status_code=409, detail="already_registered") from None
    raise HTTPException(status_code=409, detail="already_registered")


def register_public(session: Session, event_id: int, body: GroupBody) -> dict:
    event = events_repo.get_event(session, event_id)
    if event is None or event.is_cancelled:
        raise HTTPException(status_code=404, detail="event_not_found")
    if event.registration_status != "open":
        raise HTTPException(status_code=409, detail="registration_closed")
    session.rollback()
    results = []
    for index, member in enumerate(body.members):
        try:
            registration_id = register_one(session, event_id, member=member)
            results.append(
                {"index": index, "status": "created", "registration_id": registration_id}
            )
        except HTTPException as error:
            results.append({"index": index, "status": "error", "code": error.detail})
    return {"results": results}


def register_admin(session: Session, event_id: int, body: AdminRegistration, actor: Actor) -> dict:
    member = None
    if body.guest_id is None:
        if body.first_name is None or body.last_name is None or body.phone is None:
            raise HTTPException(status_code=422, detail="invalid_registration")
        member = Member(first_name=body.first_name, last_name=body.last_name, phone=body.phone)
    elif any(value is not None for value in (body.first_name, body.last_name, body.phone)):
        raise HTTPException(status_code=422, detail="invalid_registration")
    registration_id = register_one(
        session, event_id, member=member, guest_id=body.guest_id, actor=actor
    )
    return {
        "id": registration_id,
        "event_id": event_id,
        "status": "active",
        "attendance": "pending",
    }
