from typing import Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
)
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_db,
    require_active_admin,
    require_browser_origin,
    require_csrf,
)
from app.bot.dispatcher import schedule_outbox_dispatch
from app.schemas.payments import RejectBody
from app.services.auth import Actor
from app.services.finance import FinanceError
from app.services.payment_review import review_payment
from app.services.payments import admin_detail, admin_payment, admin_payments, receipt_content

router = APIRouter(tags=["payments"])


@router.get("/api/admin/payments/{payment_id}/receipt")
def admin_receipt(
    payment_id: int,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> Response:
    row = admin_payment(session, payment_id, actor)
    return Response(
        receipt_content(row),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/api/admin/payments")
def payments(
    status: Literal["pending", "approved", "rejected"] | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return admin_payments(session, status=status, actor=actor, limit=limit, offset=offset)


@router.get("/api/admin/payments/{payment_id}")
def payment_detail(
    payment_id: int,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    return admin_detail(session, admin_payment(session, payment_id, actor))


def _review_result(session: Session, call) -> dict:
    session.rollback()
    try:
        return call().body
    except FinanceError as error:
        raise HTTPException(error.status, error.code) from None


@router.post(
    "/api/admin/payments/{payment_id}/approve",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def approve_payment(
    payment_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    admin_payment(session, payment_id, actor)
    result = _review_result(
        session,
        lambda: review_payment(
            session, payment_id=payment_id, approve=True, reason=None, actor=actor, key=key
        ),
    )
    schedule_outbox_dispatch(background_tasks, request)
    return result


@router.post(
    "/api/admin/payments/{payment_id}/reject",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def reject_payment(
    payment_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    body: RejectBody | None = None,
    key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> dict:
    admin_payment(session, payment_id, actor)
    result = _review_result(
        session,
        lambda: review_payment(
            session,
            payment_id=payment_id,
            approve=False,
            reason=body.reason if body else None,
            actor=actor,
            key=key,
        ),
    )
    schedule_outbox_dispatch(background_tasks, request)
    return result
