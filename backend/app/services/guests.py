"""Contact bank, permanent guest profiles and phone normalization."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, NamedTuple

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    Guest,
    GuestNote,
    InterestTag,
    Wallet,
)
from app.repositories import events as events_repo
from app.repositories import guests as guests_repo
from app.schemas.guests import GuestFields, GuestPatch, NoteBody, TagBody, TagsBody
from app.services.finance import registration_finance

if TYPE_CHECKING:
    from app.services.auth import Actor


class GuestProfile(NamedTuple):
    guest_id: int
    wallet_id: int


def normalize_phone(value: str) -> str:
    digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    phone = re.sub(r"[\s\-]", "", value.translate(digits))
    if phone.startswith("+98"):
        phone = "0" + phone[3:]
    if not re.fullmatch(r"09[0-9]{9}", phone):
        raise ValueError("A valid Iranian mobile number is required")
    return phone


def create_guest_with_wallet(
    session: Session, *, first_name: str, last_name: str, phone: str
) -> GuestProfile:
    normalized = normalize_phone(phone)
    first_name = first_name.strip()
    last_name = last_name.strip()
    if not first_name or not last_name:
        raise ValueError("First and last name are required")
    with session.begin():
        guest = Guest(first_name=first_name, last_name=last_name, phone=normalized)
        guests_repo.add(session, guest)
        guests_repo.flush(session)
        wallet = Wallet(guest_id=guest.id, balance=0)
        guests_repo.add(session, wallet)
        guests_repo.flush(session)
        return GuestProfile(guest.id, wallet.id)


def audit(
    session: Session,
    actor: Actor,
    action: str,
    guest_id: int,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    guests_repo.add(
        session,
        AuditLog(
            actor_type="user",
            actor_id=actor.id,
            action=action,
            entity_type="guest",
            entity_id=guest_id,
            before_json=before,
            after_json=after,
        ),
    )


def summary(session: Session, guest: Guest) -> dict:
    wallet = guests_repo.wallet_by_guest(session, guest.id)
    return {
        "id": guest.id,
        "first_name": guest.first_name,
        "last_name": guest.last_name,
        "phone": guest.phone,
        "age": guest.age,
        "gender": guest.gender,
        "education": guest.education,
        "internal_note": guest.internal_note,
        "debt_ceiling": guest.debt_ceiling,
        "wallet_balance": wallet.balance if wallet else None,
        "has_account": guests_repo.has_account(session, guest.id),
        "created_at": guest.created_at,
        "updated_at": guest.updated_at,
    }


def profile(session: Session, guest: Guest) -> dict:
    data = summary(session, guest)
    data["tags"] = [
        {"id": tag.id, "name": tag.name} for tag in guests_repo.guest_tags(session, guest.id)
    ]
    notes = guests_repo.guest_notes(session, guest.id)
    data["notes"] = [
        {
            "id": note.id,
            "type": note.type,
            "text": note.text,
            "created_at": note.created_at,
            "created_by": name,
        }
        for note, name in notes
    ]
    registrations = guests_repo.guest_registrations(session, guest.id)
    history = []
    for registration, event in registrations:
        secretaries = events_repo.secretary_names(session, event.id)
        charges = guests_repo.registration_charges(session, registration.id)
        discounts = guests_repo.registration_discounts(session, registration.id)
        finance = registration_finance(session, registration.id)
        history.append(
            {
                "id": registration.id,
                "status": registration.status,
                "attendance": registration.attendance,
                "source": registration.source,
                "created_at": registration.created_at,
                "event": {
                    "id": event.id,
                    "event_number": event.event_number,
                    "title": event.title,
                    "event_date": event.event_date,
                    "is_cancelled": event.is_cancelled,
                    "hosts": event.hosts,
                    "secretaries": secretaries,
                },
                "charges": [
                    {
                        "id": charge.id,
                        "type": charge.type,
                        "description": charge.description,
                        "amount": charge.amount,
                        "is_cancelled": charge.is_cancelled,
                    }
                    for charge in charges
                ],
                "discounts": [
                    {
                        "id": item.id,
                        "amount": item.amount,
                        "reason": item.reason,
                        "actor_id": item.actor_id,
                        "actor_name": guests_repo.get_user(session, item.actor_id).full_name,
                        "original_discount_id": item.original_discount_id,
                        "created_at": item.created_at,
                    }
                    for item in discounts
                ],
                "active_charge_total": finance.active_charges,
                "settled_total": finance.active_settlements,
                "discount_total": finance.active_discounts,
                "outstanding_total": finance.debt,
            }
        )
    data["registrations"] = history
    wallet = guests_repo.wallet_by_guest(session, guest.id)
    default_ceiling = guests_repo.default_debt_ceiling(session)
    ceiling = guest.debt_ceiling if guest.debt_ceiling is not None else default_ceiling
    total_debt = sum(item["outstanding_total"] for item in history if item["status"] == "active")
    net_debt = total_debt - (wallet.balance if wallet else 0)
    data["finance_overview"] = {
        "total_debt": total_debt,
        "net_debt": net_debt,
        "debt_ceiling": ceiling,
        "over_ceiling": ceiling is not None and net_debt > ceiling,
    }
    data["wallet_transactions"] = (
        [
            {
                "id": item.id,
                "type": item.type,
                "amount": item.amount,
                "registration_id": item.registration_id,
                "note": item.note,
                "reason": item.reason,
                "original_transaction_id": item.original_transaction_id,
                "actor_name": guests_repo.get_user(session, item.actor_id).full_name
                if item.actor_type == "user" and guests_repo.get_user(session, item.actor_id)
                else None,
                "created_at": item.created_at,
            }
            for item in guests_repo.guest_wallet_transactions(session, wallet.id)
        ]
        if wallet
        else []
    )
    data["payments"] = [
        {
            "id": item.id,
            "amount": item.amount,
            "status": item.status,
            "source": item.source,
            "event_id": item.event_id,
            "created_at": item.created_at,
        }
        for item in guests_repo.guest_payments(session, guest.id)
    ]
    return data


def list_guests(
    session: Session,
    *,
    q: str,
    limit: int,
    offset: int,
    interest_tag_id: int | None,
    age_min: int | None,
    age_max: int | None,
    gender: str | None,
) -> dict:
    if age_min is not None and age_max is not None and age_min > age_max:
        raise HTTPException(status_code=422, detail="invalid_age_range")
    search = q.strip()
    normalized = None
    if search:
        try:
            normalized = normalize_phone(search)
        except ValueError:
            pass
    phone_term = (
        search.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
        .replace(" ", "")
        .replace("-", "")
    )
    total, guests = guests_repo.guest_list(
        session,
        q=q,
        normalized_phone=normalized,
        phone_term=phone_term,
        interest_tag_id=interest_tag_id,
        age_min=age_min,
        age_max=age_max,
        gender=gender,
        limit=limit,
        offset=offset,
    )
    return {
        "items": [summary(session, guest) for guest in guests],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def guest_filter_options(session: Session) -> dict:
    return {"genders": guests_repo.gender_options(session)}


def get_guest(session: Session, guest_id: int) -> dict:
    guest = guests_repo.get_guest(session, guest_id)
    if guest is None:
        raise HTTPException(status_code=404, detail="guest_not_found")
    return profile(session, guest)


def create_guest(session: Session, body: GuestFields, actor: Actor) -> dict:
    try:
        phone = normalize_phone(body.phone)
    except ValueError:
        raise HTTPException(status_code=422, detail="invalid_phone") from None
    try:
        with session.begin():
            guest = Guest(**{**body.model_dump(), "phone": phone})
            guests_repo.add(session, guest)
            guests_repo.flush(session)
            guests_repo.add(session, Wallet(guest_id=guest.id, balance=0))
            audit(session, actor, "guest.created", guest.id, after={"phone": phone})
            guests_repo.flush(session)
            result = profile(session, guest)
    except IntegrityError:
        raise HTTPException(status_code=409, detail="guest_phone_exists") from None
    return result


def update_guest(session: Session, guest_id: int, body: GuestPatch, actor: Actor) -> dict:
    changes = body.model_dump(exclude_unset=True)
    if not changes or any(
        changes.get(key) is None for key in ("first_name", "last_name", "phone") if key in changes
    ):
        raise HTTPException(status_code=422, detail="invalid_guest_update")
    if "phone" in changes:
        try:
            changes["phone"] = normalize_phone(changes["phone"])
        except ValueError:
            raise HTTPException(status_code=422, detail="invalid_phone") from None
    try:
        with session.begin():
            guest = guests_repo.guest_for_update(session, guest_id)
            if guest is None:
                raise HTTPException(status_code=404, detail="guest_not_found")
            before = {key: getattr(guest, key) for key in changes}
            for key, value in changes.items():
                setattr(guest, key, value)
            if "phone" in changes:
                account = guests_repo.account_by_guest(session, guest_id, lock=True)
                if account:
                    account.phone = changes["phone"]
            audit(session, actor, "guest.updated", guest_id, before, changes)
            guests_repo.flush(session)
            result = profile(session, guest)
    except IntegrityError:
        raise HTTPException(status_code=409, detail="guest_phone_exists") from None
    return result


def delete_guest(session: Session, guest_id: int, actor: Actor) -> None:
    with session.begin():
        guest = guests_repo.guest_for_update(session, guest_id)
        if guest is None:
            raise HTTPException(status_code=404, detail="guest_not_found")
        wallet = guests_repo.wallet_by_guest(session, guest_id, lock=True)
        if guests_repo.guest_has_history(session, guest_id, wallet):
            raise HTTPException(status_code=409, detail="guest_has_history")
        guests_repo.delete_guest_tag_links(session, guest_id)
        if wallet:
            guests_repo.delete_wallet(session, wallet)
            guests_repo.flush(session)
        guests_repo.delete_guest(session, guest)
        audit(
            session,
            actor,
            "guest.deleted",
            guest_id,
            before={"first_name": guest.first_name, "last_name": guest.last_name},
        )


def list_interest_tags(session: Session) -> list[dict]:
    return [{"id": tag.id, "name": tag.name} for tag in guests_repo.all_interest_tags(session)]


def create_interest_tag(session: Session, body: TagBody) -> dict:
    try:
        with session.begin():
            tag = InterestTag(name=body.name)
            guests_repo.add(session, tag)
            guests_repo.flush(session)
            result = {"id": tag.id, "name": tag.name}
    except IntegrityError:
        raise HTTPException(status_code=409, detail="tag_exists") from None
    return result


def set_guest_tags(session: Session, guest_id: int, body: TagsBody, actor: Actor) -> dict:
    ids = set(body.tag_ids)
    with session.begin():
        guest = guests_repo.guest_for_update(session, guest_id)
        if guest is None:
            raise HTTPException(status_code=404, detail="guest_not_found")
        found = guests_repo.existing_tag_ids(session, ids)
        if found != ids:
            raise HTTPException(status_code=422, detail="invalid_interest_tag")
        old = guests_repo.guest_tag_ids(session, guest_id)
        guests_repo.replace_guest_tags(session, guest_id, ids, old)
        audit(
            session,
            actor,
            "guest.tags_updated",
            guest_id,
            before={"tag_ids": sorted(old)},
            after={"tag_ids": sorted(ids)},
        )
        guests_repo.flush(session)
        result = profile(session, guest)
    return result


def add_guest_note(session: Session, guest_id: int, body: NoteBody, actor: Actor) -> dict:
    with session.begin():
        guest = guests_repo.get_guest(session, guest_id)
        if guest is None:
            raise HTTPException(status_code=404, detail="guest_not_found")
        note = GuestNote(
            guest_id=guest_id, type=body.type, text=body.text, created_by_user_id=actor.id
        )
        guests_repo.add(session, note)
        guests_repo.flush(session)
        audit(
            session,
            actor,
            "guest.note_added",
            guest_id,
            after={"note_id": note.id, "type": note.type},
        )
        result = {
            "id": note.id,
            "type": note.type,
            "text": note.text,
            "created_at": note.created_at,
            "created_by": guests_repo.get_user(session, actor.id).full_name,
        }
    return result
