from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_db,
    get_settings,
    require_browser_origin,
    require_csrf,
    require_super_admin,
)
from app.core.config import Settings
from app.schemas.management import CreateSecretary, SettingsPatch, UpdateSecretary
from app.services.auth import Actor
from app.services.management import (
    create_secretary,
    get_settings_values,
    get_user,
    list_users,
    update_secretary,
    update_settings_values,
)

router = APIRouter(prefix="/api/admin", tags=["management"])


@router.get("/users")
def users(
    _: Actor = Depends(require_super_admin), session: Session = Depends(get_db)
) -> list[dict]:
    return list_users(session)


@router.get("/users/{user_id}")
def user_detail(
    user_id: int, _: Actor = Depends(require_super_admin), session: Session = Depends(get_db)
) -> dict:
    return get_user(session, user_id)


@router.post(
    "/users", status_code=201, dependencies=[Depends(require_browser_origin), Depends(require_csrf)]
)
def create_user(
    body: CreateSecretary,
    actor: Actor = Depends(require_super_admin),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return create_secretary(session, body, actor, settings)


@router.patch(
    "/users/{user_id}", dependencies=[Depends(require_browser_origin), Depends(require_csrf)]
)
def update_user(
    user_id: int,
    body: UpdateSecretary,
    actor: Actor = Depends(require_super_admin),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return update_secretary(session, user_id, body, actor, settings)


@router.get("/settings")
def settings_values(
    _: Actor = Depends(require_super_admin), session: Session = Depends(get_db)
) -> dict:
    return get_settings_values(session)


@router.patch("/settings", dependencies=[Depends(require_browser_origin), Depends(require_csrf)])
def change_settings(
    body: SettingsPatch,
    actor: Actor = Depends(require_super_admin),
    session: Session = Depends(get_db),
) -> dict:
    return update_settings_values(session, body, actor)
