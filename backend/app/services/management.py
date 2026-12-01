"""Super-admin secretary accounts and system settings."""

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import hash_password
from app.models import AuditLog, Setting, User
from app.repositories import users as users_repo
from app.schemas.management import CreateSecretary, SettingsPatch, UpdateSecretary
from app.services.auth import Actor, audit, revoke_actor_sessions
from app.services.bot_links import revoke_user_bot_access


def user_view(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role,
        "is_active": user.is_active,
        "created_at": user.created_at,
        "updated_at": user.updated_at,
    }


def list_users(session: Session) -> list[dict]:
    return [user_view(user) for user in users_repo.list_users(session)]


def get_user(session: Session, user_id: int) -> dict:
    user = users_repo.get_user(session, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="user_not_found")
    return user_view(user)


def create_secretary(
    session: Session, body: CreateSecretary, actor: Actor, settings: Settings
) -> dict:
    password = body.password.get_secret_value()
    if len(password) < 12:
        raise HTTPException(status_code=422, detail="password_too_short")
    digest = hash_password(password, settings)
    try:
        with session.begin():
            user = User(
                username=body.username,
                full_name=body.full_name,
                password_hash=digest,
                role="secretary",
            )
            users_repo.add(session, user)
            users_repo.flush(session)
            audit(session, "user.created", "user", user.id, actor_type="user", actor_id=actor.id)
            result = user_view(user)
    except IntegrityError:
        raise HTTPException(status_code=409, detail="username_exists") from None
    return result


def update_secretary(
    session: Session, user_id: int, body: UpdateSecretary, actor: Actor, settings: Settings
) -> dict:
    changes = body.model_dump(exclude_unset=True)
    if not changes or any(value is None for value in changes.values()):
        raise HTTPException(status_code=422, detail="invalid_update")
    new_password = changes.pop("new_password", None)
    if new_password is not None and len(new_password.get_secret_value()) < 12:
        raise HTTPException(status_code=422, detail="password_too_short")
    digest = hash_password(new_password.get_secret_value(), settings) if new_password else None
    try:
        with session.begin():
            user = users_repo.get_user_for_update(session, user_id)
            if user is None:
                raise HTTPException(status_code=404, detail="user_not_found")
            if user.role != "secretary":
                raise HTTPException(status_code=403, detail="cannot_modify_super_admin")
            for key, value in changes.items():
                setattr(user, key, value)
            if digest is not None:
                user.password_hash = digest
            if changes.get("is_active") is False or digest is not None:
                revoke_actor_sessions(session, actor_type="user", actor_id=user.id)
            if changes.get("is_active") is False:
                revoke_user_bot_access(
                    session,
                    user_id=user.id,
                    reason="user_deactivated",
                    actor_type="user",
                    actor_id=actor.id,
                )
            audit(session, "user.updated", "user", user.id, actor_type="user", actor_id=actor.id)
            users_repo.flush(session)
            result = user_view(user)
    except IntegrityError:
        raise HTTPException(status_code=409, detail="username_exists") from None
    return result


def get_settings_values(session: Session) -> dict:
    return {record.key: record.value for record in users_repo.list_settings(session)}


def update_settings_values(session: Session, body: SettingsPatch, actor: Actor) -> dict:
    changes = body.model_dump(exclude_unset=True)
    if not changes or any(value is None for value in changes.values()):
        raise HTTPException(status_code=422, detail="invalid_settings")
    with session.begin():
        for key, value in changes.items():
            record = users_repo.get_setting(session, key)
            if record is None:
                users_repo.add(session, Setting(key=key, value=value))
            else:
                record.value = value
            users_repo.add(
                session,
                AuditLog(
                    actor_type="user",
                    actor_id=actor.id,
                    action="setting.updated",
                    entity_type="setting",
                    entity_id=0,
                    metadata_json={"key": key},
                ),
            )
    return changes
