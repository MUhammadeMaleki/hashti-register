from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, require_active_admin, require_browser_origin, require_csrf
from app.schemas.charges import FeeBody, OrderBody
from app.services.auth import Actor
from app.services.charges import (
    authorize_event,
    authorize_registration_event,
    change_entry_fee,
    change_order,
    list_charges,
)
from app.services.finance import FinanceError

router = APIRouter(prefix="/api/admin", tags=["charges"])


def _run(session: Session, call):
    session.rollback()
    try:
        return call().body
    except FinanceError as error:
        raise HTTPException(status_code=error.status, detail=error.code) from None


@router.get("/registrations/{registration_id}/charges")
def registration_charges(
    registration_id: int,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> list[dict]:
    authorize_registration_event(session, registration_id, actor)
    return list_charges(session, registration_id)


@router.post(
    "/registrations/{registration_id}/orders",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def create_order(
    registration_id: int,
    body: OrderBody,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    authorize_registration_event(session, registration_id, actor)
    return _run(
        session,
        lambda: change_order(
            session,
            registration_id=registration_id,
            charge_id=None,
            description=body.description,
            amount=body.amount,
            cancel=False,
            actor=actor,
            key=idempotency_key,
        ),
    )


@router.patch(
    "/registrations/{registration_id}/orders/{charge_id}",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def update_order(
    registration_id: int,
    charge_id: int,
    body: OrderBody,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    authorize_registration_event(session, registration_id, actor)
    return _run(
        session,
        lambda: change_order(
            session,
            registration_id=registration_id,
            charge_id=charge_id,
            description=body.description,
            amount=body.amount,
            cancel=False,
            actor=actor,
            key=idempotency_key,
        ),
    )


@router.delete(
    "/registrations/{registration_id}/orders/{charge_id}",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def cancel_order(
    registration_id: int,
    charge_id: int,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    authorize_registration_event(session, registration_id, actor)
    return _run(
        session,
        lambda: change_order(
            session,
            registration_id=registration_id,
            charge_id=charge_id,
            description=None,
            amount=None,
            cancel=True,
            actor=actor,
            key=idempotency_key,
        ),
    )


@router.patch(
    "/events/{event_id}/entry-fee",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def update_entry_fee(
    event_id: int,
    body: FeeBody,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    authorize_event(session, event_id, actor)
    return _run(
        session,
        lambda: change_entry_fee(
            session, event_id=event_id, amount=body.amount, actor=actor, key=idempotency_key
        ),
    )
