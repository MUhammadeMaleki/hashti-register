from fastapi import (
    APIRouter,
    BackgroundTasks,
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

from app.api.admin.bot_links import (
    bot_username_for,
    serialize_bot_links,
    serialize_issued_token,
)
from app.api.dependencies import (
    get_db,
    get_settings,
    require_active_guest,
    require_browser_origin,
    require_csrf,
    require_guest_context,
    require_guest_ownership,
)
from app.bot import Platform
from app.bot.dispatcher import schedule_outbox_dispatch
from app.core.config import Settings
from app.repositories import payments as payments_repo
from app.schemas.bot_links import BotLinkTokenRequest
from app.schemas.finance import AmountBody
from app.services.actor import GuestActorContext
from app.services.auth import Actor
from app.services.bot_links import (
    BotLinkError,
    issue_guest_link_token,
    list_guest_links,
    unlink_guest_platform,
)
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
    actor: GuestActorContext = Depends(require_guest_context),
    session: Session = Depends(get_db),
) -> dict:
    return my_profile(session, actor.owner_guest_id)


@router.get("/registrations")
def registrations(
    actor: GuestActorContext = Depends(require_guest_context),
    session: Session = Depends(get_db),
) -> list[dict]:
    return my_registrations(session, actor.owner_guest_id)


@router.get("/wallet")
def wallet(
    actor: GuestActorContext = Depends(require_guest_context),
    session: Session = Depends(get_db),
) -> dict:
    return my_wallet(session, actor.owner_guest_id)


@router.get("/wallet/transactions")
def transactions(
    actor: GuestActorContext = Depends(require_guest_context),
    session: Session = Depends(get_db),
) -> list[dict]:
    return my_transactions(session, actor.owner_guest_id)


@router.get("/finance")
def finance(
    actor: GuestActorContext = Depends(require_guest_context),
    session: Session = Depends(get_db),
) -> dict:
    return my_finance(session, actor.owner_guest_id)


@router.post(
    "/registrations/{registration_id}/settlements",
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def guest_settle(
    registration_id: int,
    body: AmountBody,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    actor: GuestActorContext = Depends(require_guest_context),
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
    actor: GuestActorContext = Depends(require_guest_context),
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
    background_tasks: BackgroundTasks,
    amount: int = Form(...),
    tracking_code: str | None = Form(None),
    receipt: UploadFile | None = File(None),
    key: str = Header(alias="Idempotency-Key"),
    actor: GuestActorContext = Depends(require_guest_context),
    session: Session = Depends(get_db),
) -> dict:
    try:
        result = await submit(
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
    schedule_outbox_dispatch(background_tasks, request)
    return result


@router.get("/payments")
def payments(
    actor: GuestActorContext = Depends(require_guest_context),
    session: Session = Depends(get_db),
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


@router.get("/bot-links")
def my_bot_links(
    actor: GuestActorContext = Depends(require_guest_context),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return {
        "links": serialize_bot_links(
            list_guest_links(session, guest_id=actor.owner_guest_id), settings
        )
    }


@router.post(
    "/bot-links/tokens",
    status_code=201,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def my_issue_bot_token(
    body: BotLinkTokenRequest,
    response: Response,
    actor: GuestActorContext = Depends(require_guest_context),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    try:
        issued = issue_guest_link_token(
            session,
            platform=body.platform,
            guest_id=actor.owner_guest_id,
            issued_by_type="guest",
            issued_by_id=actor.actor_id,
            is_admin_issued=False,
            short_code=body.short_code,
            bot_username=bot_username_for(settings, body.platform),
        )
    except BotLinkError as error:
        raise HTTPException(status_code=error.status, detail=error.code) from None
    response.headers["Cache-Control"] = "no-store"
    return serialize_issued_token(issued)


@router.delete(
    "/bot-links/{platform}",
    status_code=204,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def my_unlink_bot(
    platform: Platform,
    actor: GuestActorContext = Depends(require_guest_context),
    session: Session = Depends(get_db),
) -> None:
    try:
        unlink_guest_platform(
            session,
            guest_id=actor.owner_guest_id,
            platform=platform,
            reason="user_unlinked",
            actor_type="guest",
            actor_id=actor.actor_id,
        )
    except BotLinkError as error:
        raise HTTPException(status_code=error.status, detail=error.code) from None
