from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_db,
    require_active_admin,
    require_browser_origin,
    require_csrf,
    require_super_admin,
)
from app.repositories import finance as finance_repo
from app.schemas.finance import (
    AdjustmentBody,
    AdminSettlementBody,
    CancelSettlementBody,
    RefundBody,
)
from app.services.auth import Actor
from app.services.finance import FinanceError
from app.services.reports import reconcile_wallets
from app.services.settlements import (
    adjust_wallet,
    authorize_registration,
    cancel_settlement_operation,
    list_settlements,
    refund_settlement,
    settle_registration,
    settlement_operations,
)

router = APIRouter(prefix="/api/admin/finance", tags=["finance"])


def _result(session: Session, action):
    session.rollback()
    try:
        return action().body
    except FinanceError as error:
        raise HTTPException(status_code=error.status, detail=error.code) from None


def _authorize(session: Session, registration_id: int, actor: Actor) -> None:
    try:
        authorize_registration(session, registration_id, actor)
    except FinanceError as error:
        raise HTTPException(status_code=error.status, detail=error.code) from None


@router.post(
    "/registrations/{registration_id}/settlements",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def admin_settle(
    registration_id: int,
    body: AdminSettlementBody,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    _authorize(session, registration_id, actor)
    return _result(
        session,
        lambda: settle_registration(
            session,
            registration_id=registration_id,
            amount=body.amount,
            actor=actor,
            key=idempotency_key,
            discount_amount=body.discount_amount,
            discount_reason=body.discount_reason,
        ),
    )


@router.get("/registrations/{registration_id}/settlements")
def settlements(
    registration_id: int,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> list[dict]:
    _authorize(session, registration_id, actor)
    return list_settlements(session, registration_id)


@router.get("/registrations/{registration_id}/settlement-operations")
def operations(
    registration_id: int,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> list[dict]:
    _authorize(session, registration_id, actor)
    return settlement_operations(session, registration_id)


@router.post(
    "/settlement-operations/{operation_id}/cancel",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def admin_cancel_settlement_operation(
    operation_id: int,
    body: CancelSettlementBody,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return _result(
        session,
        lambda: cancel_settlement_operation(
            session, operation_id=operation_id, reason=body.reason, actor=actor, key=idempotency_key
        ),
    )


@router.post(
    "/settlements/{settlement_id}/refunds",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def admin_refund(
    settlement_id: int,
    body: RefundBody,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    registration_id = finance_repo.transaction_registration_id(session, settlement_id)
    if registration_id is None:
        raise HTTPException(status_code=404, detail="settlement_not_found")
    _authorize(session, registration_id, actor)
    return _result(
        session,
        lambda: refund_settlement(
            session,
            settlement_id=settlement_id,
            amount=body.amount,
            reason=body.reason,
            actor=actor,
            key=idempotency_key,
        ),
    )


@router.post(
    "/guests/{guest_id}/adjustments",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def admin_adjust(
    guest_id: int,
    body: AdjustmentBody,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return _result(
        session,
        lambda: adjust_wallet(
            session,
            guest_id=guest_id,
            amount=body.amount,
            note=body.note,
            actor=actor,
            key=idempotency_key,
        ),
    )


@router.get("/reconciliation")
def reconciliation(
    guest_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _: Actor = Depends(require_super_admin),
    session: Session = Depends(get_db),
) -> dict:
    return reconcile_wallets(session, guest_id=guest_id, limit=limit, offset=offset)
