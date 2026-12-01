"""Shared helpers for bot conversation handlers."""

from sqlalchemy.orm import Session, sessionmaker

from app.bot import Platform
from app.bot.clients.base import BotPlatformClient
from app.bot.keyboards import main_menu_keyboard
from app.bot.messages import format_welcome_message
from app.repositories import auth as auth_repo
from app.repositories import guests as guests_repo
from app.repositories import users as users_repo
from app.services.bot_links import get_platform_user_links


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
) -> None:
    is_guest, is_staff, _, _ = live_role_flags(
        session_factory, platform=platform, platform_user_id=user_id
    )
    welcome = format_welcome_message(is_guest_linked=is_guest, is_staff_linked=is_staff)
    text = f"{prefix}\n\n{welcome}" if prefix and include_welcome else prefix or welcome
    client.send_message(
        chat_id,
        text,
        reply_markup=main_menu_keyboard(is_guest_linked=is_guest, is_staff_linked=is_staff),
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
