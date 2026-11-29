from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Setting, User


def list_users(session: Session) -> list[User]:
    return list(session.scalars(select(User).order_by(User.id)).all())


def get_user(session: Session, user_id: int) -> User | None:
    return session.get(User, user_id)


def get_user_for_update(session: Session, user_id: int) -> User | None:
    return session.scalar(select(User).where(User.id == user_id).with_for_update())


def active_secretaries(session: Session) -> list[User]:
    return list(
        session.scalars(
            select(User)
            .where(User.role == "secretary", User.is_active.is_(True))
            .order_by(User.full_name, User.id)
        ).all()
    )


def active_secretary_ids(session: Session, ids: set[int]) -> set[int]:
    return set(
        session.scalars(
            select(User.id).where(
                User.id.in_(ids), User.role == "secretary", User.is_active.is_(True)
            )
        )
    )


def list_settings(session: Session) -> list[Setting]:
    return list(session.scalars(select(Setting)).all())


def get_setting(session: Session, key: str) -> Setting | None:
    return session.get(Setting, key)


def add(session: Session, record: object) -> None:
    session.add(record)


def flush(session: Session) -> None:
    session.flush()
