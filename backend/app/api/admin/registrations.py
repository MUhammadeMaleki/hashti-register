from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_db,
    require_browser_origin,
    require_csrf,
    require_event_secretary,
)
from app.schemas.registrations import AdminRegistration
from app.services.auth import Actor
from app.services.registrations import register_admin

router = APIRouter(prefix="/api/admin", tags=["registrations"])


@router.post(
    "/events/{event_id}/registrations",
    status_code=201,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def create_registration(
    event_id: int,
    body: AdminRegistration,
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return register_admin(session, event_id, body, actor)
