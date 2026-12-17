"""Atomic registration and entry charges, without automatic wallet withdrawals."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    Campaign,
    CampaignDelivery,
    Event,
    EventCharge,
    Guest,
    Registration,
    Wallet,
    WebRegistrationBatch,
    WebRegistrationMember,
)
from app.repositories import events as events_repo
from app.repositories import guests as guests_repo
from app.repositories import registrations as registrations_repo
from app.schemas.registrations import AdminRegistration, GroupBody, Member, WebRegistrationBody
from app.services.actor import GuestActorContext
from app.services.auth import Actor
from app.services.bot_notifications import queue_registration_batch
from app.services.guests import normalize_phone

RegistrationSource = Literal["public", "admin", "telegram", "bale"]


def _locked_event(session: Session, event_id: int, source: RegistrationSource) -> Event:
    event = events_repo.event_for_update(session, event_id)
    if event is None or (source != "admin" and event.is_historical_import):
        raise HTTPException(status_code=404, detail="event_not_found")
    if event.is_cancelled:
        raise HTTPException(status_code=409, detail="event_cancelled")
    if event.registration_status != "open":
        raise HTTPException(status_code=409, detail="registration_closed")
    return event


def _resolve_campaign_attribution(
    session: Session,
    *,
    campaign_id: int | None,
    event_id: int,
    guest_id: int,
    channel: Literal["telegram", "bale", "sms"],
) -> tuple[int | None, str | None]:
    if campaign_id is None:
        return None, None
    campaign = session.get(Campaign, campaign_id)
    if (
        campaign is None
        or campaign.kind != "event_invite"
        or campaign.target_event_id != event_id
        or campaign.confirmed_at is None
    ):
        return None, None
    delivered = session.scalar(
        select(CampaignDelivery.id).where(
            CampaignDelivery.campaign_id == campaign_id,
            CampaignDelivery.guest_id == guest_id,
            CampaignDelivery.channel == channel,
        )
    )
    if delivered is None:
        return None, None
    return campaign_id, channel


def record_campaign_bot_click(
    session: Session,
    *,
    campaign_id: int,
    guest_id: int,
    platform: Literal["telegram", "bale"],
) -> None:
    session.execute(
        update(CampaignDelivery)
        .where(
            CampaignDelivery.campaign_id == campaign_id,
            CampaignDelivery.guest_id == guest_id,
            CampaignDelivery.channel == platform,
            CampaignDelivery.clicked_at.is_(None),
        )
        .values(clicked_at=datetime.now(UTC))
    )


def _create_registration(
    session: Session,
    event: Event,
    *,
    member: Member | None,
    guest_id: int | None,
    actor: Actor | None,
    source: RegistrationSource,
    source_campaign_id: int | None = None,
    source_campaign_channel: str | None = None,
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
        source_campaign_id=source_campaign_id,
        source_campaign_channel=source_campaign_channel,
    )
    registrations_repo.add(session, registration)
    registrations_repo.flush(session)
    entry = None
    if event.entry_fee > 0:
        entry = EventCharge(
            registration_id=registration.id,
            type="entry",
            description="ورودی هشتی",
            amount=event.entry_fee,
            created_by=actor.id if actor else None,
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


def register_bot(
    session: Session,
    event_id: int,
    companions: list[Member],
    context: GuestActorContext,
    *,
    source: Literal["telegram", "bale"],
    batch_id: str,
    campaign_id: int | None = None,
) -> dict:
    """Atomically register the linked bot guest and up to 19 companions."""
    if context.channel != source:
        raise HTTPException(status_code=403, detail="forbidden")
    self_guest = guests_repo.get_guest(session, context.owner_guest_id)
    if self_guest is None:
        raise HTTPException(status_code=403, detail="forbidden")
    if len(companions) > 19:
        raise HTTPException(status_code=422, detail="too_many_members")

    normalized: list[Member] = []
    seen = {self_guest.phone}
    for index, member in enumerate(companions):
        first_name = member.first_name.strip()
        last_name = member.last_name.strip()
        if not first_name or not last_name or len(first_name) > 100 or len(last_name) > 100:
            raise HTTPException(
                status_code=422, detail={"code": "invalid_registration", "index": index}
            )
        try:
            phone = normalize_phone(member.phone)
        except ValueError:
            raise HTTPException(
                status_code=422, detail={"code": "invalid_phone", "index": index}
            ) from None
        if phone in seen:
            raise HTTPException(
                status_code=422, detail={"code": "duplicate_member", "index": index}
            )
        seen.add(phone)
        normalized.append(Member(first_name=first_name, last_name=last_name, phone=phone))

    session.rollback()
    with session.begin():
        event = _locked_event(session, event_id, source)
        for phone in sorted(member.phone for member in normalized):
            session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:phone, 0))"),
                {"phone": phone},
            )

        guests = [session.get(Guest, context.owner_guest_id)]
        guests.extend(guests_repo.guest_by_phone(session, member.phone) for member in normalized)
        existing = [
            registrations_repo.registration_by_event_guest(session, event_id, guest.id)
            if guest is not None
            else None
            for guest in guests
        ]
        for index, registration in enumerate(existing):
            if registration is not None and registration.status == "cancelled":
                raise HTTPException(
                    status_code=409,
                    detail={"code": "registration_cancelled", "index": index - 1},
                )

        attr_campaign_id, attr_channel = _resolve_campaign_attribution(
            session,
            campaign_id=campaign_id,
            event_id=event_id,
            guest_id=context.owner_guest_id,
            channel=source,
        )
        results: list[dict] = []
        created_members: list[dict] = []
        for member, guest, registration in zip(
            [None, *normalized], guests, existing, strict=True
        ):
            if registration is not None:
                result = {
                    "status": "already_registered",
                    "registration_id": registration.id,
                    "guest_id": guest.id,
                }
            else:
                created = _create_registration(
                    session,
                    event,
                    member=member,
                    guest_id=guest.id if guest is not None else None,
                    actor=None,
                    source=source,
                    source_campaign_id=attr_campaign_id,
                    source_campaign_channel=attr_channel,
                )
                created_members.append(created)
                result = {
                    "status": "created",
                    "registration_id": created["registration_id"],
                    "guest_id": created["guest_id"],
                }
            results.append(result)

        if created_members:
            queue_registration_batch(
                session,
                event=event,
                batch_id=batch_id,
                source=source,
                members=created_members,
            )

    return {
        "self": results[0],
        "companions": [
            {"index": index, **result} for index, result in enumerate(results[1:])
        ],
    }


def register_web(
    session: Session, event_id: int, body: WebRegistrationBody, context: GuestActorContext
) -> dict:
    """All-or-nothing web registration; self identity always comes from the session."""
    if context.channel != "web" or context.guest_account_id is None:
        raise HTTPException(status_code=403, detail="forbidden")
    self_guest = guests_repo.get_guest(session, context.owner_guest_id)
    if self_guest is None:
        raise HTTPException(status_code=403, detail="forbidden")
    normalized = []
    seen = {self_guest.phone}
    for index, member in enumerate(body.companions):
        if (
            not member.first_name.strip()
            or not member.last_name.strip()
            or len(member.first_name.strip()) > 100
            or len(member.last_name.strip()) > 100
        ):
            raise HTTPException(
                status_code=422, detail={"code": "invalid_registration", "index": index}
            )
        try:
            phone = normalize_phone(member.phone)
        except ValueError:
            raise HTTPException(
                status_code=422, detail={"code": "invalid_phone", "index": index}
            ) from None
        if phone in seen:
            raise HTTPException(
                status_code=422, detail={"code": "duplicate_member", "index": index}
            )
        seen.add(phone)
        normalized.append(
            Member(
                first_name=member.first_name.strip(),
                last_name=member.last_name.strip(),
                phone=phone,
            )
        )
    payload = {
        "self_guest_id": self_guest.id,
        "companions": [member.model_dump() for member in normalized],
    }
    request_hash = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    session.rollback()
    with session.begin():
        # Serialize all web attempts for one event, including identical request IDs.
        event = session.scalar(select(Event).where(Event.id == event_id).with_for_update())
        if event is None or event.is_historical_import:
            raise HTTPException(status_code=404, detail="event_not_found")
        batch = session.scalar(
            select(WebRegistrationBatch).where(
                WebRegistrationBatch.event_id == event_id,
                WebRegistrationBatch.account_id == context.guest_account_id,
                WebRegistrationBatch.request_id == body.request_id,
            )
        )
        if batch is not None:
            if batch.request_hash != request_hash:
                raise HTTPException(status_code=409, detail="request_id_reused")
            return batch.result_json
        if event.is_cancelled:
            raise HTTPException(status_code=409, detail="event_cancelled")
        if event.registration_status != "open":
            raise HTTPException(status_code=409, detail="registration_closed")
        # Event locks do not protect a newly created companion shared by two events.
        # Acquire phone locks in a stable order before looking up or creating guests.
        for phone in sorted(member.phone for member in normalized):
            session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:phone, 0))"),
                {"phone": phone},
            )
        guests = [session.get(Guest, context.owner_guest_id)]
        guests.extend(guests_repo.guest_by_phone(session, member.phone) for member in normalized)
        existing = [
            registrations_repo.registration_by_event_guest(session, event_id, guest.id)
            if guest
            else None
            for guest in guests
        ]
        for index, registration in enumerate(existing):
            if registration is not None and registration.status == "cancelled":
                raise HTTPException(
                    status_code=409, detail={"code": "registration_cancelled", "index": index - 1}
                )
        attr_campaign_id, attr_channel = _resolve_campaign_attribution(
            session,
            campaign_id=body.campaign_id,
            event_id=event_id,
            guest_id=context.owner_guest_id,
            channel="sms",
        )
        results = []
        created_members = []
        for member, guest, registration in zip([None, *normalized], guests, existing, strict=True):
            if registration is not None:
                result = {"status": "already_registered", "registration_id": registration.id}
            else:
                created = _create_registration(
                    session,
                    event,
                    member=member,
                    guest_id=guest.id if guest else None,
                    actor=None,
                    source="public",
                    source_campaign_id=attr_campaign_id,
                    source_campaign_channel=attr_channel,
                )
                created_members.append(created)
                result = {"status": "created", "registration_id": created["registration_id"]}
                guest = session.get(Guest, created["guest_id"])
            results.append((guest.id, result))
        response = {
            "self": results[0][1],
            "companions": [
                {"index": index, **result} for index, (_, result) in enumerate(results[1:])
            ],
        }
        batch = WebRegistrationBatch(
            event_id=event_id,
            account_id=context.guest_account_id,
            guest_id=context.owner_guest_id,
            request_id=body.request_id,
            request_hash=request_hash,
            result_json=response,
        )
        session.add(batch)
        session.flush()
        for index, (guest_id, result) in enumerate(results):
            session.add(
                WebRegistrationMember(
                    batch_id=batch.id,
                    member_index=index,
                    guest_id=guest_id,
                    registration_id=result["registration_id"],
                    status=result["status"],
                )
            )
        if created_members:
            queue_registration_batch(
                session,
                event=event,
                batch_id=f"web:{batch.id}",
                source="public",
                members=created_members,
            )
    return response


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
