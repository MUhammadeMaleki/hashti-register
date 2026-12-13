"""Shared helpers for bot conversation handlers."""

import logging
from functools import lru_cache
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from app.bot import Platform
from app.bot.clients.base import BotPlatformClient
from app.bot.fsm import BotState, locked_conversation
from app.bot.keyboards import main_menu_keyboard, share_contact_reply_keyboard
from app.bot.messages import format_onboarding_message, format_welcome_message
from app.repositories import auth as auth_repo
from app.repositories import guests as guests_repo
from app.repositories import users as users_repo
from app.services.bot_links import get_platform_user_links

logger = logging.getLogger(__name__)
WELCOME_PHOTO_PATH = Path(__file__).resolve().parent.parent / "assets" / "welcome.jpg"
MAX_WELCOME_CAPTION_LENGTH = 1024


@lru_cache(maxsize=1)
def _load_welcome_photo() -> bytes | None:
    try:
        if WELCOME_PHOTO_PATH.is_file():
            return WELCOME_PHOTO_PATH.read_bytes()
    except OSError:
        logger.warning("Could not read welcome photo asset at %s", WELCOME_PHOTO_PATH)
    return None


def live_role_flags(
    session_factory: sessionmaker[Session], *, platform: Platform, platform_user_id: int
) -> tuple[bool, bool, str | None, str | None]:
    """Return (is_guest_linked, is_staff_linked, guest_label, staff_label) with live checks."""
    with session_factory() as session:
        dual = get_platform_user_links(
            session, platform=platform, platform_user_id=platform_user_id
        )
        guest_active = False
        guest_label = None
        if dual.guest_link is not None and dual.guest_link.guest_id is not None:
            account = auth_repo.guest_account_by_guest_id(session, dual.guest_link.guest_id)
            if account is None or account.is_active:
                guest = guests_repo.get_guest(session, dual.guest_link.guest_id)
                if guest is not None:
                    guest_active = True
                    guest_label = f"{guest.first_name} {guest.last_name} ({guest.phone})"

        staff_active = False
        staff_label = None
        if dual.user_link is not None and dual.user_link.user_id is not None:
            user = users_repo.get_user(session, dual.user_link.user_id)
            if user is not None and user.is_active:
                staff_active = True
                role_title = "مدیر کل" if user.role == "super_admin" else "دبیر"
                staff_label = f"{user.full_name} ({role_title})"
        return guest_active, staff_active, guest_label, staff_label


def send_home_menu(
    session_factory: sessionmaker[Session],
    client: BotPlatformClient,
    *,
    platform: Platform,
    chat_id: int,
    user_id: int,
    prefix: str | None = None,
    include_welcome: bool = True,
    with_welcome_photo: bool = False,
) -> None:
    is_guest, is_staff, _, _ = live_role_flags(
        session_factory, platform=platform, platform_user_id=user_id
    )
    welcome = (
        format_welcome_message(is_guest_linked=True, is_staff_linked=is_staff)
        if is_guest
        else format_onboarding_message()
    )
    text = f"{prefix}\n\n{welcome}" if prefix and include_welcome else prefix or welcome
    if is_guest:
        markup = main_menu_keyboard(is_guest_linked=True, is_staff_linked=is_staff)
    else:
        if session_factory is not None:
            with locked_conversation(
                session_factory, platform=platform, chat_id=chat_id
            ) as (_, h):
                payment_return = h.payload.get("payment_return")
                h.set_state(
                    BotState.LINK_AWAIT_CONTACT,
                    {"payment_return": payment_return} if payment_return else {},
                )
        markup = share_contact_reply_keyboard()
    if is_guest:
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            continuation = h.payload.get("payment_return")
            if continuation:
                h.update_payload(payment_return=None)
        if continuation:
            markup["inline_keyboard"].insert(0, [{
                "text": "💳 ادامهٔ پرداخت هشتی", "callback_data": continuation,
            }])
    if with_welcome_photo and include_welcome and len(text) <= MAX_WELCOME_CAPTION_LENGTH:
        photo_bytes = _load_welcome_photo()
        if photo_bytes is not None:
            try:
                client.send_photo(
                    chat_id,
                    photo_bytes,
                    filename=WELCOME_PHOTO_PATH.name,
                    caption=text,
                    reply_markup=markup,
                )
                return
            except Exception:
                logger.warning(
                    "Failed to send welcome photo on %s; falling back to text",
                    platform,
                    exc_info=True,
                )
    client.send_message(
        chat_id,
        text,
        reply_markup=markup,
    )


def answer_callback_safely(
    client: BotPlatformClient,
    callback_query_id: str | None,
    text: str | None = None,
    *,
    show_alert: bool = False,
) -> None:
    if not callback_query_id:
        return
    try:
        client.answer_callback_query(callback_query_id, text=text, show_alert=show_alert)
    except Exception:
        pass
