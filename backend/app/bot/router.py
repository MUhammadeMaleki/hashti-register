"""Shared bot update router with 3-stage transactional dedup and private-chat enforcement."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.bot import Platform
from app.bot.clients.base import (
    BotDeliveryError,
    BotPlatformClient,
    NormalizedUpdate,
    parse_bot_api_update,
)
from app.bot.handlers.common import answer_callback_safely, live_role_flags, send_home_menu
from app.bot.handlers.events import handle_events_update
from app.bot.handlers.payment_review import handle_payment_review_update
from app.bot.handlers.payment_submit import handle_payment_submit_update
from app.bot.handlers.registration import handle_registration_update
from app.bot.handlers.start_link import handle_start_link_update
from app.bot.handlers.wallet_settle import handle_wallet_settle_update
from app.bot.messages import ERROR_MESSAGES
from app.repositories import bot as bot_repo
from app.services.bot_links import get_platform_user_links

logger = logging.getLogger(__name__)

PROCESSING_RECLAIM_AGE = timedelta(seconds=60)


class UpdateResult(StrEnum):
    PROCESSED = "PROCESSED"
    FAILED_PERMANENT = "FAILED_PERMANENT"
    DUPLICATE_FINAL = "DUPLICATE_FINAL"
    IN_PROGRESS = "IN_PROGRESS"
    TRANSIENT_ERROR = "TRANSIENT_ERROR"


class PermanentUpdateError(Exception):
    """Raised when an update payload cannot be interpreted and must not be retried."""


UpdateHandler = Callable[
    [sessionmaker[Session], NormalizedUpdate, BotPlatformClient | None],
    None,
]


def default_update_handler(
    session_factory: sessionmaker[Session],
    update: NormalizedUpdate,
    client: BotPlatformClient | None,
) -> None:
    """Dispatch private-chat updates to registered conversation handlers."""
    if client is None:
        return
    if handle_start_link_update(session_factory, update, client):
        return

    if update.chat_id is None or update.from_user_id is None:
        return
    is_guest_linked, is_staff_linked, _, _ = live_role_flags(
        session_factory,
        platform=update.platform,
        platform_user_id=update.from_user_id,
    )
    if not is_guest_linked and not is_staff_linked:
        if (update.callback_data or "").startswith("st:") and handle_wallet_settle_update(
            session_factory, update, client
        ):
            return
        with session_factory() as session:
            links = get_platform_user_links(
                session,
                platform=update.platform,
                platform_user_id=update.from_user_id,
            )
        inactive_guest = links.guest_link is not None
        answer_callback_safely(
            client,
            update.callback_query_id,
            (
                ERROR_MESSAGES["account_inactive"]
                if inactive_guest
                else "اول حسابت رو به ربات وصل کن"
            ),
            show_alert=True,
        )
        send_home_menu(
            session_factory,
            client,
            platform=update.platform,
            chat_id=update.chat_id,
            user_id=update.from_user_id,
            prefix=ERROR_MESSAGES["account_inactive"] if inactive_guest else None,
        )
        return

    for handler in (
        handle_events_update,
        handle_registration_update,
        handle_payment_submit_update,
        handle_payment_review_update,
        handle_wallet_settle_update,
    ):
        if handler(session_factory, update, client):
            return


def _extract_update_id(raw_update: object) -> int | None:
    if not isinstance(raw_update, dict):
        return None
    value = raw_update.get("update_id")
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _finalize_safely(
    session_factory: sessionmaker[Session],
    *,
    platform: Platform,
    update_id: int,
    status: str,
    now_fn: Callable[[], datetime],
    last_error: str | None = None,
) -> bool:
    try:
        with session_factory() as session, session.begin():
            bot_repo.finalize_processed_update(
                session,
                platform=platform,
                update_id=update_id,
                status=status,
                now=now_fn(),
                last_error=last_error,
            )
        return True
    except SQLAlchemyError:
        logger.exception("Failed to finalize bot update %s:%s", platform, update_id)
        return False


def _release_safely(
    session_factory: sessionmaker[Session],
    *,
    platform: Platform,
    update_id: int,
) -> None:
    try:
        with session_factory() as session, session.begin():
            bot_repo.release_processing_update(session, platform=platform, update_id=update_id)
    except SQLAlchemyError:
        logger.warning(
            "Could not release processing row %s:%s; will reclaim after timeout",
            platform,
            update_id,
        )


def process_update(
    session_factory: sessionmaker[Session],
    *,
    platform: Platform,
    raw_update: object,
    client: BotPlatformClient | None = None,
    handler: UpdateHandler | None = None,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> UpdateResult:
    """Process one incoming bot update across three explicit transaction boundaries."""
    update_id = _extract_update_id(raw_update)
    if update_id is None:
        return UpdateResult.FAILED_PERMANENT

    # Transaction 1: short dedup claim (committed before invoking handler).
    try:
        now = now_fn()
        with session_factory() as session, session.begin():
            claim_state = bot_repo.claim_processed_update(
                session,
                platform=platform,
                update_id=update_id,
                now=now,
                reclaim_before=now - PROCESSING_RECLAIM_AGE,
            )
    except SQLAlchemyError:
        logger.exception("Database error claiming update %s:%s", platform, update_id)
        return UpdateResult.TRANSIENT_ERROR

    if claim_state == "duplicate_final":
        return UpdateResult.DUPLICATE_FINAL
    if claim_state == "in_progress":
        return UpdateResult.IN_PROGRESS

    # Stage 2: normalize update, enforce private-chat-only filter, and run handler.
    try:
        normalized = (
            client.normalize_update(raw_update)
            if client is not None
            else parse_bot_api_update(platform, raw_update)
        )
    except (ValueError, PermanentUpdateError) as error:
        if not _finalize_safely(
            session_factory,
            platform=platform,
            update_id=update_id,
            status="failed_permanent",
            now_fn=now_fn,
            last_error=str(error),
        ):
            return UpdateResult.TRANSIENT_ERROR
        return UpdateResult.FAILED_PERMANENT

    if normalized.chat_type != "private" or normalized.kind == "unsupported":
        if not _finalize_safely(
            session_factory,
            platform=platform,
            update_id=update_id,
            status="processed",
            now_fn=now_fn,
        ):
            return UpdateResult.TRANSIENT_ERROR
        return UpdateResult.PROCESSED

    active_handler = handler or default_update_handler
    try:
        active_handler(session_factory, normalized, client)
    except (PermanentUpdateError, ValueError) as error:
        if not _finalize_safely(
            session_factory,
            platform=platform,
            update_id=update_id,
            status="failed_permanent",
            now_fn=now_fn,
            last_error=str(error),
        ):
            return UpdateResult.TRANSIENT_ERROR
        return UpdateResult.FAILED_PERMANENT
    except BotDeliveryError as error:
        if error.permanent:
            if not _finalize_safely(
                session_factory,
                platform=platform,
                update_id=update_id,
                status="processed",
                now_fn=now_fn,
                last_error=error.message,
            ):
                return UpdateResult.TRANSIENT_ERROR
            return UpdateResult.PROCESSED
        _release_safely(session_factory, platform=platform, update_id=update_id)
        return UpdateResult.TRANSIENT_ERROR
    except (OperationalError, TimeoutError, ConnectionError):
        logger.exception("Transient error handling update %s:%s", platform, update_id)
        _release_safely(session_factory, platform=platform, update_id=update_id)
        return UpdateResult.TRANSIENT_ERROR

    # Transaction 3: persist final processed status.
    if not _finalize_safely(
        session_factory,
        platform=platform,
        update_id=update_id,
        status="processed",
        now_fn=now_fn,
    ):
        return UpdateResult.TRANSIENT_ERROR
    return UpdateResult.PROCESSED
