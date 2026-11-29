from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_db,
    require_active_guest,
    require_browser_origin,
    require_csrf,
    require_guest_ownership,
)
from app.repositories import payments as payments_repo
from app.schemas.finance import AmountBody
from app.services.auth import Actor
from app.services.finance import FinanceError
from app.services.guest_portal import (
    my_finance,
    my_profile,
    my_registrations,
    my_transactions,
    my_wallet,
)
from app.services.payments import list_mine, receipt_content, submit
from app.services.settlements import authorize_registration, settle_registration

router = APIRouter(prefix="/api/me", tags=["finance"])


@router.get("/profile")
def profile(
    actor: Actor = Depends(require_active_guest), session: Session = Depends(get_db)
) -> dict:
    return my_profile(session, actor)


@router.get("/registrations")
def registrations(
    actor: Actor = Depends(require_active_guest), session: Session = Depends(get_db)
) -> list[dict]:
    from app.services.guest_portal import guest_id

    return my_registrations(session, guest_id(session, actor))


@router.get("/wallet")
def wallet(
    actor: Actor = Depends(require_active_guest), session: Session = Depends(get_db)
) -> dict:
    return my_wallet(session, actor)


@router.get("/wallet/transactions")
def transactions(
    actor: Actor = Depends(require_active_guest), session: Session = Depends(get_db)
) -> list[dict]:
    return my_transactions(session, actor)


@router.get("/finance")
def finance(
    actor: Actor = Depends(require_active_guest), session: Session = Depends(get_db)
) -> dict:
    return my_finance(session, actor)


@router.post(
    "/registrations/{registration_id}/settlements",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def guest_settle(
    registration_id: int,
    body: AmountBody,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_active_guest),
    session: Session = Depends(get_db),
) -> dict:
    try:
        authorize_registration(session, registration_id, actor)
        session.rollback()
        return settle_registration(
            session,
            registration_id=registration_id,
            amount=body.amount,
            actor=actor,
            key=idempotency_key,
        ).body
    except FinanceError as error:
        raise HTTPException(status_code=error.status, detail=error.code) from None


@router.post(
    "/payments",
    status_code=201,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
async def submit_independent(
    request: Request,
    amount: int = Form(...),
    tracking_code: str | None = Form(None),
    receipt: UploadFile | None = File(None),
    key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_active_guest),
    session: Session = Depends(get_db),
) -> dict:
    try:
        return await submit(
            request,
            session,
            actor,
            event_id=None,
            amount=amount,
            tracking_code=tracking_code,
            receipt=receipt,
            key=key,
        )
    except FinanceError as error:
        raise HTTPException(error.status, error.code) from None


@router.post(
    "/events/{event_id}/payments",
    status_code=201,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
async def submit_event(
    event_id: int,
    request: Request,
    amount: int = Form(...),
    tracking_code: str | None = Form(None),
    receipt: UploadFile | None = File(None),
    key: str = Header(alias="Idempotency-Key"),
    actor: Actor = Depends(require_active_guest),
    session: Session = Depends(get_db),
) -> dict:
    try:
        return await submit(
            request,
            session,
            actor,
            event_id=event_id,
            amount=amount,
            tracking_code=tracking_code,
            receipt=receipt,
            key=key,
        )
    except FinanceError as error:
        raise HTTPException(error.status, error.code) from None


@router.get("/payments")
def payments(
    actor: Actor = Depends(require_active_guest), session: Session = Depends(get_db)
) -> list[dict]:
    return list_mine(session, actor)


@router.get("/payments/{payment_id}/receipt")
def my_receipt(
    payment_id: int,
    actor: Actor = Depends(require_active_guest),
    session: Session = Depends(get_db),
) -> Response:
    require_guest_ownership(session, actor=actor, resource_type="payment", resource_id=payment_id)
    row = payments_repo.get_payment(session, payment_id)
    return Response(
        receipt_content(row),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )
