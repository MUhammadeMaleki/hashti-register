from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import AuthSession, Guest, GuestAccount, User, Wallet


def guest_account_id_by_phone(session: Session, phone: str) -> int | None:
    return session.scalar(select(GuestAccount.id).where(GuestAccount.phone == phone))


def guest_account_by_phone(
    session: Session, phone: str, *, lock: bool = False
) -> GuestAccount | None:
    statement = select(GuestAccount).where(GuestAccount.phone == phone)
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def guest_account_by_id(
    session: Session, account_id: int, *, lock: bool = False
) -> GuestAccount | None:
    if lock:
        return session.scalar(
            select(GuestAccount).where(GuestAccount.id == account_id).with_for_update()
        )
    return session.get(GuestAccount, account_id)


def guest_account_by_guest_id(
    session: Session, guest_id: int, *, lock: bool = False
) -> GuestAccount | None:
    statement = select(GuestAccount).where(GuestAccount.guest_id == guest_id)
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def user_by_username(session: Session, username: str, *, lock: bool = False) -> User | None:
    statement = select(User).where(User.username == username)
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def user_by_id(session: Session, user_id: int, *, lock: bool = False) -> User | None:
    if lock:
        return session.scalar(select(User).where(User.id == user_id).with_for_update())
    return session.get(User, user_id)


def guest_by_phone(session: Session, phone: str, *, lock: bool = False) -> Guest | None:
    statement = select(Guest).where(Guest.phone == phone)
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def wallet_id_by_guest_id(session: Session, guest_id: int) -> int | None:
    return session.scalar(select(Wallet.id).where(Wallet.guest_id == guest_id))


def auth_session_by_id(session: Session, session_id: int) -> AuthSession | None:
    return session.get(AuthSession, session_id)


def auth_session_by_refresh_hash(
    session: Session, token_hash: str, *, lock: bool = False
) -> AuthSession | None:
    statement = select(AuthSession).where(AuthSession.refresh_token_hash == token_hash)
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def auth_session_id_by_refresh_hash(session: Session, token_hash: str) -> int | None:
    return session.scalar(
        select(AuthSession.id).where(AuthSession.refresh_token_hash == token_hash)
    )


def revoke_actor_sessions(
    session: Session, *, actor_type: str, actor_id: int, revoked_at: datetime
) -> None:
    session.execute(
        update(AuthSession)
        .where(
            AuthSession.actor_type == actor_type,
            AuthSession.actor_id == actor_id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=revoked_at)
    )


def add(session: Session, record: object) -> None:
    session.add(record)


def flush(session: Session) -> None:
    session.flush()
