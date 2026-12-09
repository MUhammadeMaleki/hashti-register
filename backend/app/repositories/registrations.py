from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Event, Guest, Location, Registration, Wallet


def get_registration(session: Session, registration_id: int) -> Registration | None:
    return session.get(Registration, registration_id)


def registration_for_update(session: Session, registration_id: int) -> Registration | None:
    return session.scalar(
        select(Registration).where(Registration.id == registration_id).with_for_update()
    )


def registration_event_id(session: Session, registration_id: int) -> int | None:
    return session.scalar(select(Registration.event_id).where(Registration.id == registration_id))


def registration_by_event_guest(
    session: Session, event_id: int, guest_id: int, *, lock: bool = False
) -> Registration | None:
    statement = select(Registration).where(
        Registration.event_id == event_id, Registration.guest_id == guest_id
    )
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def registration_exists(session: Session, event_id: int, guest_id: int) -> bool:
    return registration_by_event_guest(session, event_id, guest_id) is not None


def active_event_count(session: Session, event_id: int) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(Registration)
            .where(Registration.event_id == event_id, Registration.status == "active")
        )
        or 0
    )


def add(session: Session, registration: Registration) -> None:
    session.add(registration)


def event_registration_page(
    session: Session, event_id: int, limit: int, offset: int
) -> tuple[int, list[tuple[Registration, Guest, Wallet]]]:
    total = (
        session.scalar(
            select(func.count()).select_from(Registration).where(Registration.event_id == event_id)
        )
        or 0
    )
    rows = session.execute(
        select(Registration, Guest, Wallet)
        .join(Guest, Guest.id == Registration.guest_id)
        .join(Wallet, Wallet.guest_id == Guest.id)
        .where(Registration.event_id == event_id)
        .order_by(Registration.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return total, list(rows)


def active_guest_registrations(
    session: Session, guest_id: int
) -> list[tuple[Registration, Event, str | None]]:
    return list(
        session.execute(
            select(Registration, Event, Location.title)
            .join(Event, Event.id == Registration.event_id)
            .outerjoin(Location, Location.id == Event.location_id)
            .where(Registration.guest_id == guest_id, Registration.status == "active")
            .order_by(Registration.id.desc())
        ).all()
    )


def active_for_attendance(session: Session, event_id: int) -> list[Registration]:
    return list(
        session.scalars(
            select(Registration)
            .where(
                Registration.event_id == event_id,
                Registration.status == "active",
                Registration.attendance.in_(["pending", "present", "absent_forfeited"]),
            )
            .order_by(Registration.id)
            .with_for_update()
        ).all()
    )


def active_for_event(session: Session, event_id: int) -> list[Registration]:
    return list(
        session.scalars(
            select(Registration)
            .where(
                Registration.event_id == event_id,
                Registration.status == "active",
            )
            .order_by(Registration.id)
            .with_for_update()
        ).all()
    )


def flush(session: Session) -> None:
    session.flush()
