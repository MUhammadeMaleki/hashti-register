from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Event,
    EventCharge,
    EventDiscount,
    Guest,
    GuestInterestTag,
    InterestTag,
    PaymentSubmission,
    Registration,
    Wallet,
    WalletTransaction,
)


def registration_rows(session: Session) -> list:
    charges = (
        select(
            EventCharge.registration_id.label("registration_id"),
            func.sum(EventCharge.amount).filter(EventCharge.type == "entry").label("entry"),
            func.sum(EventCharge.amount).filter(EventCharge.type == "order").label("orders"),
        )
        .where(EventCharge.is_cancelled.is_(False))
        .group_by(EventCharge.registration_id)
        .subquery()
    )
    settlements = (
        select(
            WalletTransaction.registration_id.label("registration_id"),
            (-func.sum(WalletTransaction.amount)).label("amount"),
        )
        .where(WalletTransaction.type.in_(["settlement", "refund"]))
        .group_by(WalletTransaction.registration_id)
        .subquery()
    )
    discounts = (
        select(
            EventDiscount.registration_id.label("registration_id"),
            func.sum(EventDiscount.amount).label("amount"),
        )
        .group_by(EventDiscount.registration_id)
        .subquery()
    )
    return list(
        session.execute(
            select(
                Registration.id,
                Registration.guest_id,
                Registration.status,
                Registration.attendance,
                Registration.created_at,
                Event.id,
                Event.event_number,
                Event.title,
                Event.event_date,
                Event.is_cancelled,
                Guest.first_name,
                Guest.last_name,
                Guest.phone,
                func.coalesce(charges.c.entry, 0),
                func.coalesce(charges.c.orders, 0),
                func.coalesce(settlements.c.amount, 0),
                func.coalesce(discounts.c.amount, 0),
            )
            .join(Event, Event.id == Registration.event_id)
            .join(Guest, Guest.id == Registration.guest_id)
            .outerjoin(charges, charges.c.registration_id == Registration.id)
            .outerjoin(settlements, settlements.c.registration_id == Registration.id)
            .outerjoin(discounts, discounts.c.registration_id == Registration.id)
            .order_by(Registration.id)
        ).all()
    )


def latest_transaction_dates(session: Session) -> list[tuple[int, object]]:
    return list(
        session.execute(
            select(Wallet.guest_id, func.max(WalletTransaction.created_at))
            .join(WalletTransaction, WalletTransaction.wallet_id == Wallet.id)
            .group_by(Wallet.guest_id)
        )
    )


def financial_guests(session: Session) -> list:
    return list(
        session.execute(
            select(Guest.id, Guest.first_name, Guest.last_name, Guest.phone, Wallet.balance)
            .join(Wallet, Wallet.guest_id == Guest.id)
            .order_by(Guest.id)
        ).all()
    )


def tagged_guest_ids(session: Session, interest_tag_id: int) -> set[int]:
    return set(
        session.scalars(
            select(GuestInterestTag.guest_id).where(GuestInterestTag.tag_id == interest_tag_id)
        )
    )


def all_events(session: Session) -> list[Event]:
    return list(session.scalars(select(Event)).all())


def pending_payment_count(session: Session) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(PaymentSubmission)
            .where(PaymentSubmission.status == "pending")
        )
        or 0
    )


def interest_names_for_guests(session: Session, guest_ids: set[int]) -> list[str]:
    return list(
        session.scalars(
            select(InterestTag.name)
            .join(GuestInterestTag, GuestInterestTag.tag_id == InterestTag.id)
            .where(GuestInterestTag.guest_id.in_(guest_ids))
        )
    )
