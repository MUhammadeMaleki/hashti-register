"""Browser-bound OTP authentication routes for guest accounts."""

import re
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import (
    current_actor,
    get_db,
    get_settings,
    require_browser_origin,
    require_csrf,
)
from app.core.config import Settings
from app.core.security import set_auth_cookies
from app.repositories import auth as auth_repo
from app.schemas.auth import OtpComplete, OtpPassword, OtpRequest, OtpVerify
from app.services.auth import AuthError
from app.services.guests import normalize_phone
from app.services.kavenegar import KavenegarClient
from app.services.otp_accounts import (
    change_password_with_otp,
    complete_otp_account,
    verify_otp,
)
from app.services.otp_delivery import send_otp_request

router = APIRouter(prefix="/api/auth/guest", tags=["guest-otp"])
DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]
NONCE_COOKIE = "hashti_otp_browser"
GRANT_COOKIE = "hashti_otp_grant"


@router.get("/otp/availability")
def otp_availability(settings: AppSettings) -> dict:
    return {"enabled": settings.otp_enabled}


def _otp_settings(settings: Settings) -> None:
    if not settings.otp_enabled:
        raise HTTPException(status_code=503, detail="otp_unavailable")


def _nonce(request: Request) -> str:
    value = request.cookies.get(NONCE_COOKIE, "")
    if not re.fullmatch(r"[a-f0-9]{64}", value):
        raise HTTPException(status_code=401, detail="otp_browser_required")
    return value


def _cookie(response: Response, key: str, value: str, settings: Settings) -> None:
    response.set_cookie(
        key,
        value,
        max_age=600,
        httponly=True,
        secure=settings.environment != "development",
        samesite="lax",
        path="/api/auth/guest",
    )
    response.headers["Cache-Control"] = "no-store"


def _clear_grant(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        GRANT_COOKIE,
        path="/api/auth/guest",
        secure=settings.environment != "development",
        samesite="lax",
    )


def _actor_for_set_password(
    request: Request, session: Session, settings: Settings, phone: str
) -> int:
    require_csrf(request)
    actor = current_actor(request, session, settings)
    if actor.type != "guest":
        raise HTTPException(status_code=403, detail="forbidden")
    account = auth_repo.guest_account_by_id(session, actor.id)
    if account is None or account.phone != phone or account.password_hash is not None:
        raise HTTPException(status_code=403, detail="forbidden")
    session.rollback()
    return actor.id


@router.post("/otp/request", dependencies=[Depends(require_browser_origin)])
def otp_request(
    body: OtpRequest,
    request: Request,
    response: Response,
    session: DbSession,
    settings: AppSettings,
) -> dict:
    _otp_settings(settings)
    try:
        phone = normalize_phone(body.phone)
    except ValueError:
        raise HTTPException(status_code=422, detail="invalid_phone") from None
    if body.purpose == "set_password":
        _actor_for_set_password(request, session, settings, phone)
    nonce = request.cookies.get(NONCE_COOKIE, "")
    if not re.fullmatch(r"[a-f0-9]{64}", nonce):
        nonce = secrets.token_hex(32)
    origin_ip = request.client.host if request.client else "127.0.0.1"
    with KavenegarClient.from_otp_settings(settings) as provider:
        result = send_otp_request(
            request.app.state.sessions,
            settings=settings,
            client=provider,
            phone=phone,
            purpose=body.purpose,
            browser_nonce=nonce,
            origin_ip=origin_ip,
        )
    _cookie(response, NONCE_COOKIE, nonce, settings)
    if result.status == "rate_limited":
        raise HTTPException(status_code=429, detail="otp_rate_limited")
    if result.status in {"send_failed", "expired"}:
        raise HTTPException(status_code=503, detail="otp_unavailable")
    return {"challenge_id": result.challenge_id, "expires_in": 180, "retry_after": 60}


@router.post("/otp/verify", dependencies=[Depends(require_browser_origin)])
def otp_verify(
    body: OtpVerify,
    request: Request,
    response: Response,
    session: DbSession,
    settings: AppSettings,
) -> dict:
    _otp_settings(settings)
    nonce = _nonce(request)
    actor_id = None
    if body.purpose == "set_password":
        try:
            phone = normalize_phone(body.phone)
        except ValueError:
            raise HTTPException(status_code=422, detail="invalid_phone") from None
        actor_id = _actor_for_set_password(request, session, settings, phone)
    try:
        outcome = verify_otp(
            session,
            challenge_id=body.challenge_id,
            phone=body.phone,
            purpose=body.purpose,
            code=body.code.get_secret_value(),
            browser_nonce=nonce,
            settings=settings,
            actor_account_id=actor_id,
        )
    except (AuthError, ValueError):
        raise HTTPException(status_code=401, detail="invalid_otp") from None
    if outcome.tokens:
        set_auth_cookies(response, outcome.tokens, settings)
    if outcome.grant:
        _cookie(response, GRANT_COOKIE, outcome.grant, settings)
    return {"status": outcome.status, "must_change_password": outcome.must_change_password}


@router.post("/account/complete", dependencies=[Depends(require_browser_origin)])
def account_complete(
    body: OtpComplete,
    request: Request,
    response: Response,
    session: DbSession,
    settings: AppSettings,
) -> dict:
    _otp_settings(settings)
    try:
        tokens, guest_id = complete_otp_account(
            session,
            grant_token=request.cookies.get(GRANT_COOKIE, ""),
            browser_nonce=_nonce(request),
            first_name=body.first_name,
            last_name=body.last_name,
            password=body.password.get_secret_value() if body.password else None,
            settings=settings,
        )
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=409, detail="account_conflict") from None
    except AuthError as error:
        raise HTTPException(status_code=error.status, detail=error.code) from None
    _clear_grant(response, settings)
    set_auth_cookies(response, tokens, settings)
    return {"status": "authenticated", "guest_id": guest_id}


def _change_password(
    purpose: str,
    body: OtpPassword,
    request: Request,
    response: Response,
    session: Session,
    settings: Settings,
    actor_id: int | None = None,
) -> dict:
    _otp_settings(settings)
    try:
        tokens = change_password_with_otp(
            session,
            grant_token=request.cookies.get(GRANT_COOKIE, ""),
            browser_nonce=_nonce(request),
            purpose=purpose,
            new_password=body.new_password.get_secret_value(),
            settings=settings,
            actor_account_id=actor_id,
        )
    except AuthError as error:
        raise HTTPException(status_code=error.status, detail=error.code) from None
    _clear_grant(response, settings)
    set_auth_cookies(response, tokens, settings)
    return {"status": "password_changed"}


@router.post("/password/reset", dependencies=[Depends(require_browser_origin)])
def otp_password_reset(
    body: OtpPassword,
    request: Request,
    response: Response,
    session: DbSession,
    settings: AppSettings,
) -> dict:
    return _change_password("password_reset", body, request, response, session, settings)


@router.post("/password/set", dependencies=[Depends(require_browser_origin), Depends(require_csrf)])
def otp_password_set(
    body: OtpPassword,
    request: Request,
    response: Response,
    session: DbSession,
    settings: AppSettings,
) -> dict:
    actor = current_actor(request, session, settings)
    if actor.type != "guest":
        raise HTTPException(status_code=403, detail="forbidden")
    return _change_password("set_password", body, request, response, session, settings, actor.id)
