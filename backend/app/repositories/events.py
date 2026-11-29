from datetime import date, time

from sqlalchemy import and_, delete, func, or_, select, text
from sqlalchemy.orm import Session

from app.models import (
    Event,
    EventSecretary,
    Guest,
    Location,
    PaymentSubmission,
    Registration,
    Setting,
    User,
)


def get_event(session: Session, event_id: int) -> Event | None:
    return session.get(Event, event_id)


def event_for_update(session: Session, event_id: int) -> Event | None:
    return session.scalar(select(Event).where(Event.id == event_id).with_for_update())


def active_event(session: Session, event_id: int) -> Event | None:
    return session.scalar(select(Event).where(Event.id == event_id, Event.is_cancelled.is_(False)))


def event_secretary_id(session: Session, event_id: int, user_id: int) -> int | None:
    return session.scalar(
        select(EventSecretary.user_id).where(
            EventSecretary.event_id == event_id, EventSecretary.user_id == user_id
        )
    )


def event_secretary_ids(session: Session, event_id: int) -> set[int]:
    return set(
        session.scalars(select(EventSecretary.user_id).where(EventSecretary.event_id == event_id))
    )


def inactive_historical_secretary_ids(session: Session, event_id: int) -> set[int]:
    return set(
        session.scalars(
            select(User.id)
            .join(EventSecretary, EventSecretary.user_id == User.id)
            .where(EventSecretary.event_id == event_id, User.is_active.is_(False))
        )
    )


def secretaries(session: Session, event_id: int) -> list[tuple[int, str, bool]]:
    return list(
        session.execute(
            select(User.id, User.full_name, User.is_active)
            .join(EventSecretary, EventSecretary.user_id == User.id)
            .where(EventSecretary.event_id == event_id)
            .order_by(User.id)
        ).all()
    )


def secretary_names(session: Session, event_id: int) -> list[str]:
    return list(
        session.execute(
            select(User.full_name)
            .join(EventSecretary, EventSecretary.user_id == User.id)
            .where(EventSecretary.event_id == event_id)
            .order_by(User.id)
        )
        .scalars()
        .all()
    )


def add_event(session: Session, event: Event) -> None:
    session.add(event)


def add_secretaries(session: Session, event_id: int, user_ids: set[int]) -> None:
    session.add_all(
        EventSecretary(event_id=event_id, user_id=user_id) for user_id in sorted(user_ids)
    )


def replace_secretaries(
    session: Session, event_id: int, preserved: set[int], old: set[int]
) -> None:
    session.execute(
        delete(EventSecretary).where(
            EventSecretary.event_id == event_id,
            EventSecretary.user_id.not_in(preserved),
        )
    )
    add_secretaries(session, event_id, preserved - old)


def delete_secretaries(session: Session, event_id: int) -> None:
    session.execute(delete(EventSecretary).where(EventSecretary.event_id == event_id))


def delete_event(session: Session, event: Event) -> None:
    session.delete(event)


def event_has_registrations(session: Session, event_id: int) -> bool:
    return (
        session.scalar(select(Registration.id).where(Registration.event_id == event_id).limit(1))
        is not None
    )


def event_has_payments(session: Session, event_id: int) -> bool:
    return (
        session.scalar(
            select(PaymentSubmission.id).where(PaymentSubmission.event_id == event_id).limit(1)
        )
        is not None
    )


def get_location(session: Session, location_id: int) -> Location | None:
    return session.get(Location, location_id)


def location_for_update(session: Session, location_id: int) -> Location | None:
    return session.scalar(select(Location).where(Location.id == location_id).with_for_update())


def location_event_count(session: Session, location_id: int) -> int:
    return session.scalar(
        select(func.count()).select_from(Event).where(Event.location_id == location_id)
    )


def location_event_ids(session: Session, location_id: int) -> set[int]:
    return set(session.scalars(select(Event.id).where(Event.location_id == location_id)))


def assigned_event_ids(session: Session, user_id: int, event_ids: set[int]) -> set[int]:
    return set(
        session.scalars(
            select(EventSecretary.event_id).where(
                EventSecretary.user_id == user_id,
                EventSecretary.event_id.in_(event_ids),
            )
        )
    )


def add_location(session: Session, location: Location) -> None:
    session.add(location)


def delete_location(session: Session, location: Location) -> None:
    session.delete(location)


def location_list(session: Session, limit: int, offset: int) -> tuple[int, list[Location]]:
    total = session.scalar(select(func.count()).select_from(Location))
    rows = session.scalars(
        select(Location).order_by(Location.title, Location.id).limit(limit).offset(offset)
    ).all()
    return total, list(rows)


def event_filters(
    *,
    cancelled: bool | None,
    date_from: date | None,
    date_to: date | None,
    period: str,
    registration_status: str | None,
    q: str,
    today: date,
    current_time: time,
) -> list:
    filters = []
    started_today = and_(
        Event.event_date == today, Event.start_time.is_not(None), Event.start_time < current_time
    )
    if period == "upcoming":
        filters.extend(
            [
                Event.is_cancelled.is_(False),
                Event.is_historical_import.is_(False),
                or_(
                    Event.event_date > today,
                    Event.event_date.is_(None),
                    and_(
                        Event.event_date == today,
                        or_(Event.start_time.is_(None), Event.start_time >= current_time),
                    ),
                ),
            ]
        )
    elif period == "archive":
        filters.extend(
            [
                Event.is_cancelled.is_(False),
                or_(Event.is_historical_import.is_(True), Event.event_date < today, started_today),
            ]
        )
    elif period == "cancelled":
        filters.append(Event.is_cancelled.is_(True))
    if cancelled is not None:
        filters.append(Event.is_cancelled.is_(cancelled))
    if registration_status is not None:
        filters.append(Event.registration_status == registration_status)
    if date_from is not None:
        filters.append(Event.event_date >= date_from)
    if date_to is not None:
        filters.append(Event.event_date <= date_to)
    search = q.strip()
    if search:
        normalized = search.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        matches = [
            Event.title.ilike(f"%{escaped}%", escape="\\"),
            Event.hosts.ilike(f"%{escaped}%", escape="\\"),
        ]
        if normalized.isdecimal():
            matches.append(Event.event_number == int(normalized))
        filters.append(or_(*matches))
    return filters


def event_list(session: Session, filters: list, limit: int, offset: int) -> tuple[int, list[Event]]:
    total = session.scalar(select(func.count()).select_from(Event).where(*filters))
    rows = session.scalars(
        select(Event)
        .where(*filters)
        .order_by(Event.event_number.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return total, list(rows)


def public_event_list(
    session: Session,
    *,
    period: str,
    limit: int,
    offset: int,
    today: date,
    current_time: time,
) -> tuple[int, list[Event]]:
    started_today = and_(
        Event.event_date == today, Event.start_time.is_not(None), Event.start_time < current_time
    )
    filters = [Event.is_cancelled.is_(False)]
    if period == "archive":
        filters.append(
            or_(Event.is_historical_import.is_(True), Event.event_date < today, started_today)
        )
        ordering = (Event.event_date.desc().nulls_last(), Event.event_number.desc())
    else:
        filters.append(Event.is_historical_import.is_(False))
        filters.append(
            or_(
                Event.event_date > today,
                Event.event_date.is_(None),
                and_(
                    Event.event_date == today,
                    or_(Event.start_time.is_(None), Event.start_time >= current_time),
                ),
            )
        )
        ordering = (Event.event_date.asc().nulls_last(), Event.event_number.asc())
    total = session.scalar(select(func.count()).select_from(Event).where(*filters))
    rows = session.scalars(
        select(Event).where(*filters).order_by(*ordering).limit(limit).offset(offset)
    ).all()
    return total, list(rows)


def public_stats(session: Session) -> tuple[int, int, int]:
    cafe_count = session.scalar(select(func.count()).select_from(Location))
    guest_count = session.scalar(select(func.count()).select_from(Guest))
    event_count = session.scalar(
        select(func.count()).select_from(Event).where(Event.is_cancelled.is_(False))
    )
    return cafe_count, guest_count, event_count


def public_settings(session: Session) -> list[Setting]:
    public_keys = {
        "organization_name",
        "telegram_support_link",
        "bale_support_link",
        "support_phone",
        "card_number",
        "account_holder",
    }
    return list(session.scalars(select(Setting).where(Setting.key.in_(public_keys))).all())


def all_locations(session: Session) -> list[Location]:
    return list(session.scalars(select(Location)).all())


def all_events(session: Session) -> list[Event]:
    return list(session.scalars(select(Event)).all())


def existing_event_numbers(session: Session, numbers: list[int]) -> set[int]:
    return set(
        session.scalars(
            select(Event.event_number).where(
                Event.event_number.in_(numbers), Event.number_released.is_(False)
            )
        )
    )


def event_number_exists(session: Session, event_number: int) -> bool:
    return (
        session.scalar(
            select(Event.id).where(
                Event.event_number == event_number, Event.number_released.is_(False)
            )
        )
        is not None
    )


def lock_numbers(session: Session) -> None:
    session.execute(text("SELECT pg_advisory_xact_lock(720284511)"))


def next_event_number(session: Session) -> int:
    return (
        session.scalar(select(func.max(Event.event_number)).where(Event.number_released.is_(False)))
        or 0
    ) + 1


def movable_events_after(session: Session, event_number: int) -> list[Event]:
    return list(
        session.scalars(
            select(Event)
            .where(
                Event.number_released.is_(False),
                Event.is_cancelled.is_(False),
                Event.event_number > event_number,
            )
            .order_by(Event.event_number, Event.id)
            .with_for_update()
        ).all()
    )


def occupied_event_numbers(session: Session, moving_ids: set[int]) -> set[int]:
    return set(
        session.scalars(
            select(Event.event_number).where(
                Event.number_released.is_(False), Event.id.not_in(moving_ids)
            )
        )
    )


def add(session: Session, record: object) -> None:
    session.add(record)


def flush(session: Session) -> None:
    session.flush()
