from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_db,
    require_active_admin,
    require_browser_origin,
    require_csrf,
    require_event_secretary,
)
from app.services.auth import Actor
from app.services.cancellations import (
    cancel_registration,
    change_event_cancellation,
    reactivate_registration,
)
from app.services.charges import authorize_registration_event
from app.services.finance import FinanceError

router = APIRouter(prefix="/api/admin", tags=["cancellations"])


def _run(session: Session, call) -> dict:
    session.rollback()
    try:
        return call().body
    except FinanceError as error:
        raise HTTPException(status_code=error.status, detail=error.code) from None


@router.post(
    "/events/{event_id}/cancel",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def cancel_event(
    event_id: int,
    key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return _run(
        session,
        lambda: change_event_cancellation(
            session, event_id=event_id, reactivate=False, actor=actor, key=key
        ),
    )


@router.post(
    "/events/{event_id}/reactivate",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def reactivate_event(
    event_id: int,
    key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return _run(
        session,
        lambda: change_event_cancellation(
            session, event_id=event_id, reactivate=True, actor=actor, key=key
        ),
    )


@router.post(
    "/registrations/{registration_id}/cancel",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def cancel_registration_route(
    registration_id: int,
    key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    authorize_registration_event(session, registration_id, actor)
    return _run(
        session,
        lambda: cancel_registration(session, registration_id=registration_id, actor=actor, key=key),
    )


@router.post(
    "/registrations/{registration_id}/reactivate",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def reactivate_registration_route(
    registration_id: int,
    key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    authorize_registration_event(session, registration_id, actor)
    return _run(
        session,
        lambda: reactivate_registration(
            session, registration_id=registration_id, actor=actor, key=key
        ),
    )
