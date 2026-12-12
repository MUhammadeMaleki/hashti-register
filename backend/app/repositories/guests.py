from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.models import (
    BotLink,
    BotLinkToken,
    Event,
    EventCharge,
    EventDiscount,
    Guest,
    GuestAccount,
    GuestInterestTag,
    GuestNote,
    InterestTag,
    PaymentSubmission,
    Registration,
    Setting,
    User,
    Wallet,
    WalletTransaction,
    WebRegistrationBatch,
)


def get_guest(session: Session, guest_id: int) -> Guest | None:
    return session.get(Guest, guest_id)


def guest_for_update(session: Session, guest_id: int) -> Guest | None:
    return session.scalar(select(Guest).where(Guest.id == guest_id).with_for_update())


def guest_by_phone(session: Session, phone: str, *, lock: bool = False) -> Guest | None:
    statement = select(Guest).where(Guest.phone == phone)
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def wallet_by_guest(session: Session, guest_id: int, *, lock: bool = False) -> Wallet | None:
    statement = select(Wallet).where(Wallet.guest_id == guest_id)
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def wallet_id_by_guest(session: Session, guest_id: int) -> int | None:
    return session.scalar(select(Wallet.id).where(Wallet.guest_id == guest_id))


def account_by_guest(session: Session, guest_id: int, *, lock: bool = False) -> GuestAccount | None:
    statement = select(GuestAccount).where(GuestAccount.guest_id == guest_id)
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def has_account(session: Session, guest_id: int) -> bool:
    return (
        session.scalar(select(GuestAccount.id).where(GuestAccount.guest_id == guest_id)) is not None
    )


def guest_tags(session: Session, guest_id: int) -> list[InterestTag]:
    return list(
        session.scalars(
            select(InterestTag)
            .join(GuestInterestTag, GuestInterestTag.tag_id == InterestTag.id)
            .where(GuestInterestTag.guest_id == guest_id)
            .order_by(InterestTag.name)
        )
    )


def guest_notes(session: Session, guest_id: int) -> list[tuple[GuestNote, str]]:
    return list(
        session.execute(
            select(GuestNote, User.full_name)
            .join(User, User.id == GuestNote.created_by_user_id)
            .where(GuestNote.guest_id == guest_id)
            .order_by(GuestNote.created_at.desc(), GuestNote.id.desc())
        ).all()
    )


def guest_registrations(session: Session, guest_id: int) -> list[tuple[Registration, Event]]:
    return list(
        session.execute(
            select(Registration, Event)
            .join(Event, Event.id == Registration.event_id)
            .where(Registration.guest_id == guest_id)
            .order_by(Event.event_date.desc().nulls_last(), Registration.id.desc())
        ).all()
    )


def registration_charges(session: Session, registration_id: int) -> list[EventCharge]:
    return list(
        session.scalars(
            select(EventCharge)
            .where(EventCharge.registration_id == registration_id)
            .order_by(EventCharge.id)
        ).all()
    )


def registration_discounts(session: Session, registration_id: int) -> list[EventDiscount]:
    return list(
        session.scalars(
            select(EventDiscount)
            .where(EventDiscount.registration_id == registration_id)
            .order_by(EventDiscount.id)
        ).all()
    )


def get_user(session: Session, user_id: int) -> User | None:
    return session.get(User, user_id)


def default_debt_ceiling(session: Session) -> int | None:
    return session.scalar(select(Setting.value).where(Setting.key == "default_debt_ceiling"))


def guest_wallet_transactions(session: Session, wallet_id: int) -> list[WalletTransaction]:
    return list(
        session.scalars(
            select(WalletTransaction)
            .where(WalletTransaction.wallet_id == wallet_id)
            .order_by(WalletTransaction.created_at.desc(), WalletTransaction.id.desc())
        ).all()
    )


def guest_payments(session: Session, guest_id: int) -> list[PaymentSubmission]:
    return list(
        session.scalars(
            select(PaymentSubmission)
            .where(PaymentSubmission.guest_id == guest_id)
            .order_by(PaymentSubmission.created_at.desc())
        ).all()
    )


def guest_list(
    session: Session,
    *,
    q: str,
    normalized_phone: str | None,
    phone_term: str,
    interest_tag_id: int | None,
    age_min: int | None,
    age_max: int | None,
    gender: str | None,
    limit: int,
    offset: int,
) -> tuple[int, list[Guest]]:
    search = q.strip()
    filters = []
    if interest_tag_id is not None:
        filters.append(
            Guest.id.in_(
                select(GuestInterestTag.guest_id).where(GuestInterestTag.tag_id == interest_tag_id)
            )
        )
    if age_min is not None:
        filters.append(Guest.age >= age_min)
    if age_max is not None:
        filters.append(Guest.age <= age_max)
    if gender:
        filters.append(Guest.gender == gender)
    if search:
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        escaped_phone = phone_term.replace("\\", "\\\\").replace("%", "\\%")
        escaped_phone = escaped_phone.replace("_", "\\_")
        filters.append(
            or_(
                Guest.phone == normalized_phone
                if normalized_phone
                else Guest.phone.ilike(f"%{escaped_phone}%", escape="\\"),
                Guest.first_name.ilike(pattern, escape="\\"),
                Guest.last_name.ilike(pattern, escape="\\"),
                (Guest.first_name + " " + Guest.last_name).ilike(pattern, escape="\\"),
            )
        )
    total = session.scalar(select(func.count()).select_from(Guest).where(*filters))
    guests = session.scalars(
        select(Guest)
        .where(*filters)
        .order_by(Guest.created_at.desc(), Guest.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return total, list(guests)


def gender_options(session: Session) -> list[str]:
    return list(
        session.scalars(
            select(Guest.gender)
            .where(Guest.gender.is_not(None), Guest.gender != "")
            .distinct()
            .order_by(Guest.gender)
        ).all()
    )


def guest_has_history(session: Session, guest_id: int, wallet: Wallet | None) -> bool:
    return bool(
        has_account(session, guest_id)
        or session.scalar(
            select(WebRegistrationBatch.id).where(WebRegistrationBatch.guest_id == guest_id)
        )
        or session.scalar(select(Registration.id).where(Registration.guest_id == guest_id))
        or session.scalar(
            select(PaymentSubmission.id).where(PaymentSubmission.guest_id == guest_id)
        )
        or session.scalar(select(GuestNote.id).where(GuestNote.guest_id == guest_id))
        or session.scalar(select(BotLink.id).where(BotLink.guest_id == guest_id).limit(1))
        or session.scalar(select(BotLinkToken.id).where(BotLinkToken.guest_id == guest_id).limit(1))
        or (
            wallet
            and (
                wallet.balance != 0
                or session.scalar(
                    select(WalletTransaction.id).where(WalletTransaction.wallet_id == wallet.id)
                )
            )
        )
    )


def delete_guest_tag_links(session: Session, guest_id: int) -> None:
    session.execute(delete(GuestInterestTag).where(GuestInterestTag.guest_id == guest_id))


def delete_wallet(session: Session, wallet: Wallet) -> None:
    session.delete(wallet)


def delete_guest(session: Session, guest: Guest) -> None:
    session.delete(guest)


def all_interest_tags(session: Session) -> list[InterestTag]:
    return list(session.scalars(select(InterestTag).order_by(InterestTag.name)))


def existing_tag_ids(session: Session, ids: set[int]) -> set[int]:
    return set(session.scalars(select(InterestTag.id).where(InterestTag.id.in_(ids))))


def guest_tag_ids(session: Session, guest_id: int) -> set[int]:
    return set(
        session.scalars(
            select(GuestInterestTag.tag_id).where(GuestInterestTag.guest_id == guest_id)
        )
    )


def replace_guest_tags(session: Session, guest_id: int, ids: set[int], old: set[int]) -> None:
    session.execute(
        delete(GuestInterestTag).where(
            GuestInterestTag.guest_id == guest_id, GuestInterestTag.tag_id.not_in(ids)
        )
    )
    session.add_all(
        GuestInterestTag(guest_id=guest_id, tag_id=tag_id) for tag_id in sorted(ids - old)
    )


def existing_phones(session: Session, phones: list[str]) -> set[str]:
    return set(session.scalars(select(Guest.phone).where(Guest.phone.in_(phones))))


def phone_exists(session: Session, phone: str) -> bool:
    return session.scalar(select(Guest.id).where(Guest.phone == phone)) is not None


def add(session: Session, record: object) -> None:
    session.add(record)


def flush(session: Session) -> None:
    session.flush()
