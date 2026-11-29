from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Event, EventSecretary, Guest, PaymentSubmission


def get_payment(session: Session, payment_id: int) -> PaymentSubmission | None:
    return session.get(PaymentSubmission, payment_id)


def payment_for_update(session: Session, payment_id: int) -> PaymentSubmission | None:
    return session.scalar(
        select(PaymentSubmission).where(PaymentSubmission.id == payment_id).with_for_update()
    )


def event_secretary_id(session: Session, event_id: int, user_id: int) -> int | None:
    return session.scalar(
        select(EventSecretary.user_id).where(
            EventSecretary.event_id == event_id,
            EventSecretary.user_id == user_id,
        )
    )


def payment_guest(session: Session, guest_id: int) -> Guest | None:
    return session.get(Guest, guest_id)


def payment_event(session: Session, event_id: int) -> Event | None:
    return session.get(Event, event_id)


def guest_payments(session: Session, guest_id: int) -> list[PaymentSubmission]:
    return list(
        session.scalars(
            select(PaymentSubmission)
            .where(
                PaymentSubmission.guest_id == guest_id,
            )
            .order_by(PaymentSubmission.id.desc())
        ).all()
    )


def admin_payment_page(
    session: Session,
    *,
    status: str | None,
    actor_id: int,
    is_super_admin: bool,
    limit: int,
    offset: int,
) -> tuple[int, list[PaymentSubmission]]:
    filters = []
    if status is not None:
        filters.append(PaymentSubmission.status == status)
    if not is_super_admin:
        assigned = select(EventSecretary.event_id).where(EventSecretary.user_id == actor_id)
        filters.append(PaymentSubmission.event_id.in_(assigned))
    total = session.scalar(select(func.count()).select_from(PaymentSubmission).where(*filters)) or 0
    rows = session.scalars(
        select(PaymentSubmission)
        .where(*filters)
        .order_by(PaymentSubmission.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return total, list(rows)


def event_guest_payments(
    session: Session, event_id: int, guest_ids: list[int]
) -> list[PaymentSubmission]:
    return list(
        session.scalars(
            select(PaymentSubmission)
            .where(
                PaymentSubmission.event_id == event_id,
                PaymentSubmission.guest_id.in_(guest_ids),
            )
            .order_by(PaymentSubmission.id.desc())
        ).all()
    )


def add(session: Session, record: object) -> None:
    session.add(record)


def flush(session: Session) -> None:
    session.flush()
