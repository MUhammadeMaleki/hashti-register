"""Reusable session, origin, CSRF and actor guards."""

import secrets
from collections.abc import Iterator
from datetime import UTC, datetime
from urllib.parse import urlsplit

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import ACCESS_COOKIE, CSRF_COOKIE, parse_access_token
from app.repositories import auth as auth_repo
from app.repositories import events as events_repo
from app.repositories import finance as finance_repo
from app.repositories import payments as payments_repo
from app.repositories import registrations as registrations_repo
from app.services.actor import GuestActorContext, web_guest_context
from app.services.auth import Actor


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Iterator[Session]:
    with request.app.state.sessions() as session:
        yield session


def require_browser_origin(request: Request, settings: Settings = Depends(get_settings)) -> None:
    origin = request.headers.get("origin")
    allowed_origins = {settings.public_origin}
    if settings.environment == "development":
        configured = urlsplit(settings.public_origin)
        if configured.hostname in {"localhost", "127.0.0.1"}:
            alternate_host = "localhost" if configured.hostname == "127.0.0.1" else "127.0.0.1"
            port = f":{configured.port}" if configured.port is not None else ""
            allowed_origins.add(f"{configured.scheme}://{alternate_host}{port}")
    if origin not in allowed_origins:
        raise HTTPException(status_code=403, detail="invalid_origin")
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site not in {None, "same-origin"}:
        raise HTTPException(status_code=403, detail="invalid_origin")


def require_csrf(request: Request) -> None:
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get("x-csrf-token")
    if not cookie or not header or not secrets.compare_digest(cookie, header):
        raise HTTPException(status_code=403, detail="invalid_csrf")


def current_actor(
    request: Request,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Actor:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="invalid_session")
    try:
        claims = parse_access_token(token, settings)
        actor_type = claims["actor_type"]
        actor_id = int(claims["sub"])
        session_id = int(claims["sid"])
        if actor_type not in {"user", "guest"} or actor_id <= 0 or session_id <= 0:
            raise ValueError("Invalid token claims")
    except (jwt.PyJWTError, ValueError, TypeError, KeyError):
        raise HTTPException(status_code=401, detail="invalid_session") from None
    record = auth_repo.auth_session_by_id(session, session_id)
    account = (
        auth_repo.user_by_id(session, actor_id)
        if actor_type == "user"
        else auth_repo.guest_account_by_id(session, actor_id)
    )
    now = datetime.now(UTC)
    if (
        record is None
        or record.actor_type != actor_type
        or record.actor_id != actor_id
        or record.revoked_at is not None
        or record.expires_at <= now
        or account is None
        or not account.is_active
    ):
        raise HTTPException(status_code=401, detail="invalid_session")
    actor = Actor(
        type=actor_type,
        id=actor_id,
        session_id=session_id,
        role=account.role if actor_type == "user" else None,
        must_change_password=account.must_change_password if actor_type == "guest" else False,
    )
    session.rollback()
    return actor


def require_active_admin(actor: Actor = Depends(current_actor)) -> Actor:
    if actor.type != "user":
        raise HTTPException(status_code=403, detail="forbidden")
    return actor


def require_super_admin(actor: Actor = Depends(require_active_admin)) -> Actor:
    if actor.role != "super_admin":
        raise HTTPException(status_code=403, detail="forbidden")
    return actor


def require_event_secretary(
    event_id: int,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> Actor:
    if events_repo.get_event(session, event_id) is None:
        raise HTTPException(status_code=404, detail="event_not_found")
    assigned = (
        actor.role == "super_admin"
        or events_repo.event_secretary_id(session, event_id, actor.id) is not None
    )
    session.rollback()
    if not assigned:
        raise HTTPException(status_code=403, detail="forbidden")
    return actor


def require_active_guest(actor: Actor = Depends(current_actor)) -> Actor:
    if actor.type != "guest" or actor.must_change_password:
        raise HTTPException(status_code=403, detail="forbidden")
    return actor


def require_guest_context(
    actor: Actor = Depends(require_active_guest), session: Session = Depends(get_db)
) -> GuestActorContext:
    account = auth_repo.guest_account_by_id(session, actor.id)
    if account is None or not account.is_active:
        raise HTTPException(status_code=403, detail="forbidden")
    context = web_guest_context(account)
    session.rollback()
    return context


def require_guest_ownership(
    session: Session, *, actor: Actor, resource_type: str, resource_id: int
) -> int:
    """Return the guest profile ID, hiding other guests' resources as not found."""
    if actor.type != "guest" or actor.must_change_password:
        raise HTTPException(status_code=403, detail="forbidden")
    account = auth_repo.guest_account_by_id(session, actor.id)
    if account is None or not account.is_active:
        raise HTTPException(status_code=403, detail="forbidden")
    if resource_type == "registration":
        resource = registrations_repo.get_registration(session, resource_id)
    elif resource_type == "payment":
        resource = payments_repo.get_payment(session, resource_id)
    elif resource_type == "wallet":
        resource = finance_repo.wallet_by_id(session, resource_id)
    else:
        resource = None
    if resource is None or resource.guest_id != account.guest_id:
        raise HTTPException(status_code=404, detail="resource_not_found")
    return account.guest_id
