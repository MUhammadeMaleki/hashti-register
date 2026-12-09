from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_db,
    require_active_admin,
    require_browser_origin,
    require_csrf,
    require_event_secretary,
)
from app.repositories import registrations as registrations_repo
from app.repositories.financial_registrations import FinancialFilter, MessageKind
from app.schemas.attendance import AttendanceBody
from app.services.attendance import change_attendance, list_event_registrations
from app.services.auth import Actor
from app.services.charges import authorize_event
from app.services.finance import FinanceError
from app.services.financial_registrations import list_financial_registrations

router = APIRouter(prefix="/api/admin", tags=["attendance"])


@router.get("/events/{event_id}/registrations")
def event_registrations(
    event_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return list_event_registrations(session, event_id, limit, offset)


@router.get("/events/{event_id}/financial-registrations")
def event_financial_registrations(
    event_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    filter_by: FinancialFilter = Query(default="all", alias="filter"),
    message_kind: MessageKind = Query(default="bill"),
    _: Actor = Depends(require_event_secretary),
    session: Session = Depends(get_db),
) -> dict:
    return list_financial_registrations(
        session,
        event_id=event_id,
        limit=limit,
        offset=offset,
        filter_by=filter_by,
        message_kind=message_kind,
    )


@router.post(
    "/registrations/{registration_id}/attendance",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def set_attendance(
    registration_id: int,
    body: AttendanceBody,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    event_id = registrations_repo.registration_event_id(session, registration_id)
    if event_id is None:
        raise HTTPException(status_code=404, detail="registration_not_found")
    authorize_event(session, event_id, actor)
    session.rollback()
    try:
        return change_attendance(
            session,
            registration_id=registration_id,
            target=body.attendance,
            actor=actor,
            key=idempotency_key,
        ).body
    except FinanceError as error:
        raise HTTPException(status_code=error.status, detail=error.code) from None
