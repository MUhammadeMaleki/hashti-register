"""Atomic registration and entry charges, without automatic wallet withdrawals."""

from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import AuditLog, Event, EventCharge, Guest, Registration, Wallet
from app.repositories import events as events_repo
from app.repositories import guests as guests_repo
from app.repositories import registrations as registrations_repo
from app.schemas.registrations import AdminRegistration, GroupBody, Member
from app.services.auth import Actor
from app.services.bot_notifications import queue_registration_batch
from app.services.guests import normalize_phone

RegistrationSource = Literal["public", "admin", "telegram", "bale"]


def _locked_event(
    session: Session, event_id: int, source: RegistrationSource
) -> Event:
    event = events_repo.event_for_update(session, event_id)
    if event is None or (source != "admin" and (event.is_cancelled or event.is_historical_import)):
        raise HTTPException(status_code=404, detail="event_not_found")
    if event.is_cancelled:
        raise HTTPException(status_code=409, detail="event_cancelled")
    if event.registration_status != "open":
        raise HTTPException(status_code=409, detail="registration_closed")
    return event


def _create_registration(
    session: Session,
    event: Event,
    *,
    member: Member | None,
    guest_id: int | None,
    actor: Actor | None,
    source: RegistrationSource,
) -> dict:
    phone = None
    if guest_id is None:
        if member is None or not member.first_name.strip() or not member.last_name.strip():
            raise HTTPException(status_code=422, detail="invalid_registration")
        if len(member.first_name.strip()) > 100 or len(member.last_name.strip()) > 100:
            raise HTTPException(status_code=422, detail="invalid_registration")
        try:
            phone = normalize_phone(member.phone)
        except ValueError:
            raise HTTPException(status_code=422, detail="invalid_phone") from None

    if guest_id is not None:
        guest = guests_repo.get_guest(session, guest_id)
        if guest is None:
            raise HTTPException(status_code=404, detail="guest_not_found")
        is_new_guest = False
    else:
        guest = guests_repo.guest_by_phone(session, phone)
        is_new_guest = guest is None
        if guest is None:
            guest = Guest(
                first_name=member.first_name.strip(),
                last_name=member.last_name.strip(),
                phone=phone,
            )
            guests_repo.add(session, guest)
            guests_repo.flush(session)
            guests_repo.add(session, Wallet(guest_id=guest.id, balance=0))
    if registrations_repo.registration_exists(session, event.id, guest.id):
        raise HTTPException(status_code=409, detail="already_registered")
    registration = Registration(
        event_id=event.id,
        guest_id=guest.id,
        status="active",
        attendance="pending",
        source=source,
    )
    registrations_repo.add(session, registration)
    registrations_repo.flush(session)
    entry = None
    if event.entry_fee > 0:
        entry = EventCharge(
            registration_id=registration.id, type="entry", description="ورودی هشتی",
            amount=event.entry_fee, created_by=actor.id if actor else None,
        )
        session.add(entry)
        session.flush()
    registrations_repo.add(
        session,
        AuditLog(
            actor_type="user" if actor else "system",
            actor_id=actor.id if actor else None,
            action="registration.created",
            entity_type="registration",
            entity_id=registration.id,
            after_json={
                "event_id": event.id,
                "guest_id": guest.id,
                "source": registration.source,
                "entry_charge_id": entry.id if entry else None,
                "entry_fee": event.entry_fee,
            },
        ),
    )
    return {
        "registration_id": registration.id,
        "guest_id": guest.id,
        "first_name": guest.first_name,
        "last_name": guest.last_name,
        "phone": guest.phone,
        "is_new_guest": is_new_guest,
    }


def _register_member(
    session: Session,
    event: Event,
    *,
    member: Member | None,
    guest_id: int | None,
    actor: Actor | None,
    source: RegistrationSource,
) -> dict:
    for attempt in range(2):
        try:
            with session.begin_nested():
                return _create_registration(
                    session,
                    event,
                    member=member,
                    guest_id=guest_id,
                    actor=actor,
                    source=source,
                )
        except IntegrityError:
            if attempt == 1:
                raise HTTPException(status_code=409, detail="already_registered") from None
    raise HTTPException(status_code=409, detail="already_registered")


def register_one(
    session: Session,
    event_id: int,
    *,
    member: Member | None = None,
    guest_id: int | None = None,
    actor: Actor | None = None,
    source: RegistrationSource = "public",
) -> int:
    with session.begin():
        event = _locked_event(session, event_id, source)
        created = _register_member(
            session,
            event,
            member=member,
            guest_id=guest_id,
            actor=actor,
            source=source,
        )
    return created["registration_id"]


def register_public(
    session: Session,
    event_id: int,
    body: GroupBody,
    *,
    source: Literal["public", "telegram", "bale"] = "public",
    batch_id: str | None = None,
) -> dict:
    event = events_repo.get_event(session, event_id)
    if event is None or event.is_cancelled or event.is_historical_import:
        raise HTTPException(status_code=404, detail="event_not_found")
    if event.registration_status != "open":
        raise HTTPException(status_code=409, detail="registration_closed")
    session.rollback()
    batch_id = batch_id or uuid4().hex
    results = []
    created_members = []
    with session.begin():
        locked_event = _locked_event(session, event_id, source)
        for index, member in enumerate(body.members):
            try:
                created = _register_member(
                    session,
                    locked_event,
                    member=member,
                    guest_id=None,
                    actor=None,
                    source=source,
                )
                created_members.append(created)
                results.append(
                    {
                        "index": index,
                        "status": "created",
                        "registration_id": created["registration_id"],
                    }
                )
            except HTTPException as error:
                results.append({"index": index, "status": "error", "code": error.detail})
        if created_members:
            queue_registration_batch(
                session,
                event=locked_event,
                batch_id=batch_id,
                source=source,
                members=created_members,
            )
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
        session, event_id, member=member, guest_id=body.guest_id, actor=actor, source="admin"
    )
    return {
        "id": registration_id,
        "event_id": event_id,
        "status": "active",
        "attendance": "pending",
    }
