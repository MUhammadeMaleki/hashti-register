"""Authenticated guest profile, wallet and registration projections."""

from sqlalchemy.orm import Session

from app.repositories import auth as auth_repo
from app.repositories import finance as finance_repo
from app.repositories import guests as guests_repo
from app.repositories import registrations as registrations_repo
from app.services.auth import Actor
from app.services.finance import registration_finance


def guest_id(session: Session, actor: Actor) -> int:
    return auth_repo.guest_account_by_id(session, actor.id).guest_id


def my_registrations(session: Session, owner_id: int) -> list[dict]:
    rows = registrations_repo.active_guest_registrations(session, owner_id)
    registrations = []
    for registration, event, location_title in rows:
        state = registration_finance(session, registration.id)
        registrations.append(
            {
                "id": registration.id,
                "event_id": event.id,
                "event_number": event.event_number,
                "title": event.title,
                "poster_url": (
                    f"/api/public/events/{event.id}/poster" if event.poster_path else None
                ),
                "event_date": event.event_date,
                "start_time": event.start_time,
                "time_mode": event.time_mode,
                "time_text": event.time_text,
                "location_mode": event.location_mode,
                "location_text": event.location_text,
                "location_title": (location_title if event.location_mode == "exact" else None),
                "entry_fee": event.entry_fee,
                "attendance": registration.attendance,
                "is_cancelled": event.is_cancelled,
                "active_charges": state.active_charges,
                "active_settlements": state.active_settlements,
                "active_discounts": state.active_discounts,
                "debt": state.debt,
            }
        )
    return registrations


def my_profile(session: Session, actor: Actor) -> dict:
    guest = guests_repo.get_guest(session, guest_id(session, actor))
    return {
        "id": guest.id,
        "first_name": guest.first_name,
        "last_name": guest.last_name,
        "phone": guest.phone,
        "age": guest.age,
        "gender": guest.gender,
        "education": guest.education,
    }


def my_wallet(session: Session, actor: Actor) -> dict:
    owner_id = guest_id(session, actor)
    wallet = finance_repo.wallet_by_guest(session, owner_id)
    registrations = my_registrations(session, owner_id)
    return {
        "balance": wallet.balance,
        "event_debts": [
            {
                "registration_id": row["id"],
                "event_id": row["event_id"],
                "event_number": row["event_number"],
                "title": row["title"],
                "debt": row["debt"],
            }
            for row in registrations
        ],
    }


def my_transactions(session: Session, actor: Actor) -> list[dict]:
    wallet = finance_repo.wallet_by_guest(session, guest_id(session, actor))
    rows = finance_repo.wallet_transactions(session, wallet.id)
    return [
        {
            "id": row.id,
            "type": row.type,
            "amount": row.amount,
            "registration_id": row.registration_id,
            "note": row.note,
            "created_at": row.created_at,
        }
        for row in rows
    ]


def my_finance(session: Session, actor: Actor) -> dict:
    account = auth_repo.guest_account_by_id(session, actor.id)
    wallet = finance_repo.wallet_by_guest(session, account.guest_id)
    registrations = my_registrations(session, account.guest_id)
    transactions = finance_repo.wallet_transactions(session, wallet.id, limit=50)
    return {
        "wallet_balance": wallet.balance,
        "registrations": registrations,
        "transactions": [
            {
                "id": row.id,
                "type": row.type,
                "amount": row.amount,
                "registration_id": row.registration_id,
                "note": row.note,
                "created_at": row.created_at,
            }
            for row in transactions
        ],
    }
