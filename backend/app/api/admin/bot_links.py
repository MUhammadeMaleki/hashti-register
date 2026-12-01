"""Admin self-service and guest bot-link management endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_db,
    get_settings,
    require_active_admin,
    require_browser_origin,
    require_csrf,
)
from app.bot import Platform
from app.core.config import Settings
from app.repositories import guests as guests_repo
from app.schemas.bot_links import BotLinkTokenRequest
from app.services.auth import Actor
from app.services.bot_links import (
    BotLinkError,
    BotLinkView,
    IssuedBotToken,
    issue_guest_link_token,
    issue_user_link_token,
    list_guest_links,
    list_user_links,
    unlink_guest_platform,
    unlink_user_platform,
)

router = APIRouter(prefix="/api/admin", tags=["bot-links"])

PLATFORMS: tuple[Platform, Platform] = ("telegram", "bale")


def bot_username_for(settings: Settings, platform: Platform) -> str | None:
    return settings.telegram_bot_username if platform == "telegram" else settings.bale_bot_username


def bot_enabled_for(settings: Settings, platform: Platform) -> bool:
    return settings.telegram_bot_enabled if platform == "telegram" else settings.bale_bot_enabled


def serialize_bot_links(links: list[BotLinkView], settings: Settings) -> list[dict]:
    by_platform = {item.platform: item for item in links}
    rows = []
    for platform in PLATFORMS:
        item = by_platform.get(platform)
        rows.append(
            {
                "platform": platform,
                "linked": item is not None,
                "bot_enabled": bot_enabled_for(settings, platform),
                "bot_username": bot_username_for(settings, platform),
                "linked_via": item.linked_via if item is not None else None,
                "linked_at": item.linked_at.isoformat() if item is not None else None,
            }
        )
    return rows


def serialize_issued_token(issued: IssuedBotToken) -> dict:
    return {
        "platform": issued.platform,
        "token": issued.token,
        "deep_link": issued.deep_link,
        "is_short_code": issued.is_short_code,
        "expires_at": issued.expires_at.isoformat(),
    }


@router.get("/me/bot-links")
def admin_me_bot_links(
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return {"links": serialize_bot_links(list_user_links(session, user_id=actor.id), settings)}


@router.post(
    "/me/bot-links/tokens",
    status_code=201,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def admin_me_issue_bot_token(
    body: BotLinkTokenRequest,
    response: Response,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    try:
        issued = issue_user_link_token(
            session,
            platform=body.platform,
            user_id=actor.id,
            short_code=body.short_code,
            bot_username=bot_username_for(settings, body.platform),
        )
    except BotLinkError as error:
        raise HTTPException(status_code=error.status, detail=error.code) from None
    response.headers["Cache-Control"] = "no-store"
    return serialize_issued_token(issued)


@router.delete(
    "/me/bot-links/{platform}",
    status_code=204,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def admin_me_unlink_bot(
    platform: Platform,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> None:
    try:
        unlink_user_platform(session, user_id=actor.id, platform=platform)
    except BotLinkError as error:
        raise HTTPException(status_code=error.status, detail=error.code) from None


@router.get("/guests/{guest_id}/bot-links")
def admin_guest_bot_links(
    guest_id: int,
    _: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    if guests_repo.get_guest(session, guest_id) is None:
        raise HTTPException(status_code=404, detail="guest_not_found")
    return {
        "guest_id": guest_id,
        "links": serialize_bot_links(list_guest_links(session, guest_id=guest_id), settings),
    }


@router.post(
    "/guests/{guest_id}/bot-link-tokens",
    status_code=201,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def admin_issue_guest_bot_token(
    guest_id: int,
    body: BotLinkTokenRequest,
    response: Response,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    try:
        issued = issue_guest_link_token(
            session,
            platform=body.platform,
            guest_id=guest_id,
            issued_by_type="user",
            issued_by_id=actor.id,
            is_admin_issued=True,
            short_code=body.short_code,
            bot_username=bot_username_for(settings, body.platform),
        )
    except BotLinkError as error:
        raise HTTPException(status_code=error.status, detail=error.code) from None
    response.headers["Cache-Control"] = "no-store"
    return serialize_issued_token(issued)


@router.delete(
    "/guests/{guest_id}/bot-links/{platform}",
    status_code=204,
    dependencies=[Depends(require_browser_origin), Depends(require_csrf)],
)
def admin_revoke_guest_bot_link(
    guest_id: int,
    platform: Platform,
    actor: Actor = Depends(require_active_admin),
    session: Session = Depends(get_db),
) -> None:
    if guests_repo.get_guest(session, guest_id) is None:
        raise HTTPException(status_code=404, detail="guest_not_found")
    session.rollback()
    try:
        unlink_guest_platform(
            session,
            guest_id=guest_id,
            platform=platform,
            reason="admin_revoked",
            actor_type="user",
            actor_id=actor.id,
        )
    except BotLinkError as error:
        raise HTTPException(status_code=error.status, detail=error.code) from None
