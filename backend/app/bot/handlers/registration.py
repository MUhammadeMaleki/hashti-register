"""Handlers for individual and group (up to 10 members) bot event registration."""

import html

from fastapi import HTTPException
from sqlalchemy.orm import Session, sessionmaker

from app.bot import Platform
from app.bot.clients.bale import BALE_CAPABILITIES
from app.bot.clients.base import BotPlatformClient, NormalizedUpdate
from app.bot.fsm import BotState, locked_conversation
from app.bot.handlers.common import answer_callback_safely, send_home_menu
from app.bot.handlers.events import load_open_event_for_bot
from app.bot.keyboards import (
    cancel_only_keyboard,
    group_edit_members_keyboard,
    group_review_keyboard,
    persistent_nav_keyboard,
    share_contact_reply_keyboard,
)
from app.bot.messages import (
    ERROR_MESSAGES,
    format_event_label,
    format_group_draft_summary,
    format_group_registration_result,
    persian_digits,
)
from app.models import Event
from app.schemas.registrations import GroupBody, Member
from app.services.bot_links import BotLinkError, normalize_contact_phone
from app.services.registrations import register_public

MAX_GROUP_MEMBERS = 10
REG_SHARE_CONTACT_BUTTON = "📱 ارسال شمارهٔ خودم"


def _can_offer_share_contact(
    platform: Platform, *, members: list[dict], edit_index: int | None
) -> bool:
    if len(members) > 0 or edit_index is not None:
        return False
    return platform == "telegram" or BALE_CAPABILITIES.supports_share_contact_owner


def _can_add_more(mode: str, members: list[dict]) -> bool:
    if mode == "group":
        return len(members) < MAX_GROUP_MEMBERS
    return len(members) == 0


def _send_review_summary(
    client: BotPlatformClient,
    *,
    chat_id: int,
    payload: dict,
    nonce: str,
) -> None:
    members = list(payload.get("members") or [])
    mode = str(payload.get("mode") or "single")
    text = format_group_draft_summary(
        int(payload["event_number"]),
        str(payload["event_title"]),
        members,
    )
    if mode == "group" and len(members) >= MAX_GROUP_MEMBERS:
        text += f"\n\n👥 فهرست {persian_digits(MAX_GROUP_MEMBERS)} نفره شد؛ حالا می‌تونی ثبتش کنی."
    client.send_message(
        chat_id,
        text,
        reply_markup=group_review_keyboard(
            nonce,
            can_add_more=_can_add_more(mode, members),
            member_count=len(members),
        ),
    )


def _prompt_first_name(
    client: BotPlatformClient,
    *,
    chat_id: int,
    event_number: int,
    event_title: str,
    mode: str,
    member_number: int,
    editing_name: str | None = None,
) -> None:
    event_label = html.escape(
        f"{format_event_label(event_number)} — {persian_digits(event_title)}"
    )
    if editing_name is not None:
        safe_name = html.escape(editing_name)
        text = (
            f"✏️ داری اطلاعات نفر {persian_digits(member_number)} ({safe_name}) رو ویرایش می‌کنی.\n\n"
            "<b>نام کوچک</b> جدیدش رو بنویس 👇"
        )
    elif mode == "group":
        text = (
            f"👥 ثبت‌نام گروهی برای {event_label} "
            f"(تا {persian_digits(MAX_GROUP_MEMBERS)} نفر)\n\n"
            f"اول <b>نام کوچک</b> نفر {persian_digits(member_number)} رو بنویس 👇"
        )
    else:
        text = (
            f"👤 ثبت‌نام یک‌نفره برای {event_label}\n\n"
            "اول <b>نام کوچک</b> رو بنویس 👇"
        )
    client.send_message(
        chat_id, text, reply_markup=cancel_only_keyboard(), parse_mode="HTML"
    )


def _handle_callback(
    session_factory: sessionmaker[Session],
    update: NormalizedUpdate,
    client: BotPlatformClient,
) -> bool:
    if update.chat_id is None or update.from_user_id is None:
        return False
    data = update.callback_data or ""
    if not data.startswith("rg:"):
        return False

    chat_id = update.chat_id
    user_id = update.from_user_id
    platform = update.platform
    parts = data.split(":")

    # Start individual or group registration: rg:single:{event_id} | rg:group:{event_id}
    if len(parts) == 3 and parts[1] in {"single", "group"}:
        if not parts[2].isdecimal():
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True
        mode = parts[1]
        event_id = int(parts[2])
        with session_factory() as session:
            detail, _, error_code = load_open_event_for_bot(session, event_id)
        if error_code is not None or detail is None:
            answer_callback_safely(client, update.callback_query_id)
            send_home_menu(
                session_factory,
                client,
                platform=platform,
                chat_id=chat_id,
                user_id=user_id,
                prefix=ERROR_MESSAGES.get(
                    error_code or "event_not_found", ERROR_MESSAGES["event_not_found"]
                ),
            )
            return True

        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            h.set_state(
                BotState.REG_FIRST_NAME,
                {
                    "event_id": detail["id"],
                    "event_number": detail["event_number"],
                    "event_title": detail["title"],
                    "mode": mode,
                    "members": [],
                    "draft": {},
                    "edit_index": None,
                    "has_reply_keyboard": False,
                },
            )
        answer_callback_safely(client, update.callback_query_id)
        _prompt_first_name(
            client,
            chat_id=chat_id,
            event_number=detail["event_number"],
            event_title=detail["title"],
            mode=mode,
            member_number=1,
        )
        return True

    # Add next member: rg:add:{nonce}
    if len(parts) == 3 and parts[1] == "add":
        nonce = parts[2]
        stale = False
        limit_reached = False
        prompt_info: tuple[int, str, str, int] | None = None
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if h.state != BotState.REG_REVIEW_GROUP or not h.verify_nonce(nonce):
                stale = True
            else:
                payload = h.payload
                members = list(payload.get("members") or [])
                mode = str(payload.get("mode") or "single")
                if not _can_add_more(mode, members):
                    limit_reached = True
                else:
                    payload["draft"] = {}
                    payload["edit_index"] = None
                    payload["has_reply_keyboard"] = False
                    h.set_state(BotState.REG_FIRST_NAME, payload)
                    prompt_info = (
                        int(payload["event_number"]),
                        str(payload["event_title"]),
                        mode,
                        len(members) + 1,
                    )
        if stale:
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True
        if limit_reached:
            answer_callback_safely(
                client,
                update.callback_query_id,
                f"این گروه پر شده؛ برای هر ثبت‌نام تا {persian_digits(MAX_GROUP_MEMBERS)} نفر "
                "جا داریم 👥",
            )
            return True
        answer_callback_safely(client, update.callback_query_id)
        assert prompt_info is not None
        _prompt_first_name(
            client,
            chat_id=chat_id,
            event_number=prompt_info[0],
            event_title=prompt_info[1],
            mode=prompt_info[2],
            member_number=prompt_info[3],
        )
        return True

    # Open edit/delete list: rg:edit:{nonce}
    if len(parts) == 3 and parts[1] == "edit":
        nonce = parts[2]
        stale = False
        members: list[dict] = []
        new_nonce: str | None = None
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if h.state != BotState.REG_REVIEW_GROUP or not h.verify_nonce(nonce):
                stale = True
            else:
                payload = h.payload
                members = list(payload.get("members") or [])
                if not members:
                    stale = True
                else:
                    new_nonce = h.set_state(BotState.REG_EDIT_SELECT, payload, generate_nonce=True)
        if stale or new_nonce is None:
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True
        answer_callback_safely(client, update.callback_query_id)
        client.send_message(
            chat_id,
            "✏️ کدوم نفر رو می‌خوای ویرایش یا حذف کنی؟ از فهرست زیر انتخابش کن 👇",
            reply_markup=group_edit_members_keyboard(members, new_nonce),
        )
        return True

    # Return from edit list to review summary: rg:back:{nonce}
    if len(parts) == 3 and parts[1] == "back":
        nonce = parts[2]
        stale = False
        payload: dict = {}
        new_nonce = None
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if h.state != BotState.REG_EDIT_SELECT or not h.verify_nonce(nonce):
                stale = True
            else:
                payload = h.payload
                new_nonce = h.set_state(BotState.REG_REVIEW_GROUP, payload, generate_nonce=True)
        if stale or new_nonce is None:
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True
        answer_callback_safely(client, update.callback_query_id)
        _send_review_summary(client, chat_id=chat_id, payload=payload, nonce=new_nonce)
        return True

    # Delete or start editing a specific member: rg:del:{idx}:{nonce} | rg:edt:{idx}:{nonce}
    if len(parts) == 4 and parts[1] in {"del", "edt"}:
        action, raw_idx, nonce = parts[1], parts[2], parts[3]
        if not raw_idx.isdecimal():
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True
        idx = int(raw_idx)
        stale = False
        payload = {}
        new_nonce = None
        editing_name: str | None = None
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if h.state != BotState.REG_EDIT_SELECT or not h.verify_nonce(nonce):
                stale = True
            else:
                payload = h.payload
                members = list(payload.get("members") or [])
                if idx < 0 or idx >= len(members):
                    stale = True
                elif action == "del":
                    members.pop(idx)
                    payload["members"] = members
                    new_nonce = h.set_state(
                        BotState.REG_REVIEW_GROUP, payload, generate_nonce=True
                    )
                else:
                    target = members[idx]
                    editing_name = f"{target['first_name']} {target['last_name']}".strip()
                    payload["edit_index"] = idx
                    payload["draft"] = {}
                    payload["has_reply_keyboard"] = False
                    h.set_state(BotState.REG_FIRST_NAME, payload)
        if stale:
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True
        answer_callback_safely(client, update.callback_query_id)
        if action == "del":
            assert new_nonce is not None
            _send_review_summary(client, chat_id=chat_id, payload=payload, nonce=new_nonce)
        else:
            _prompt_first_name(
                client,
                chat_id=chat_id,
                event_number=int(payload["event_number"]),
                event_title=str(payload["event_title"]),
                mode=str(payload.get("mode") or "single"),
                member_number=idx + 1,
                editing_name=editing_name,
            )
        return True

    # Final idempotent submission: rg:sub:{nonce}
    if len(parts) == 3 and parts[1] == "sub":
        nonce = parts[2]
        stale = False
        error_code: str | None = None
        result_payload: tuple[int, str, list[dict], list[dict]] | None = None

        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if h.state != BotState.REG_REVIEW_GROUP or not h.verify_nonce(nonce):
                stale = True
            else:
                payload = h.payload
                members = list(payload.get("members") or [])
                if not members or len(members) > MAX_GROUP_MEMBERS:
                    stale = True
                else:
                    event_id = int(payload["event_id"])
                    event_number = int(payload["event_number"])
                    event_title = str(payload["event_title"])
                    batch_id = f"bot:{platform}:{chat_id}:{nonce}"
                    group_body = GroupBody(
                        members=[
                            Member(
                                first_name=str(member["first_name"]),
                                last_name=str(member["last_name"]),
                                phone=str(member["phone"]),
                            )
                            for member in members
                        ]
                    )
                    try:
                        with session_factory() as reg_session:
                            response = register_public(
                                reg_session,
                                event_id,
                                group_body,
                                source=platform,
                                batch_id=batch_id,
                            )
                        result_payload = (event_number, event_title, members, response["results"])
                    except HTTPException as error:
                        detail = (
                            error.detail if isinstance(error.detail, str) else "temporary_error"
                        )
                        error_code = detail
                    h.reset_to_idle()

        if stale:
            answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
            return True

        answer_callback_safely(client, update.callback_query_id)
        if error_code is not None:
            send_home_menu(
                session_factory,
                client,
                platform=platform,
                chat_id=chat_id,
                user_id=user_id,
                prefix=ERROR_MESSAGES.get(error_code, ERROR_MESSAGES["temporary_error"]),
            )
            return True

        assert result_payload is not None
        summary_text = format_group_registration_result(*result_payload)
        with session_factory() as session:
            event = session.get(Event, event_id)
            entry_fee = event.entry_fee if event is not None else 0
        if entry_fee > 0 and any(
            row["status"] in {"created", "already_registered"} for row in result_payload[3]
        ):
            summary_text += (
                "\n\n💳 ثبت‌نامت انجام شد؛ می‌تونی الان ورودی خودت رو پرداخت کنی یا بعداً برگردی."
            )
            if len(result_payload[2]) > 1:
                summary_text += (
                    "\nرسید فقط برای حساب خودت ثبت می‌شه. اگر برای همراهت هم واریز کردی، "
                    "اضافهٔ مبلغ در کیف پولت می‌مونه؛ به دبیر بگو سهم همراهت رو از کیف پول تو "
                    "کم و به کیف پول او اضافه کنه و تسویه‌اش رو انجام بده."
                )
            client.send_message(chat_id, summary_text, reply_markup={"inline_keyboard": [
                [{"text": "💳 پرداخت ورودی من", "callback_data": f"st:event:{event_id}"}],
                [{"text": "بعداً پرداخت می‌کنم", "callback_data": "mn:home"}],
            ]})
            return True
        send_home_menu(
            session_factory,
            client,
            platform=platform,
            chat_id=chat_id,
            user_id=user_id,
            prefix=summary_text,
            include_welcome=False,
        )
        return True

    answer_callback_safely(client, update.callback_query_id, ERROR_MESSAGES["stale_button"])
    return True


def _handle_message(
    session_factory: sessionmaker[Session],
    update: NormalizedUpdate,
    client: BotPlatformClient,
) -> bool:
    if update.chat_id is None or update.from_user_id is None:
        return False

    chat_id = update.chat_id
    platform = update.platform
    text = (update.text or "").strip()

    with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
        state = h.state
        payload = h.payload

    if state == BotState.REG_FIRST_NAME:
        if not text or len(text) > 100:
            client.send_message(
                chat_id,
                ERROR_MESSAGES["invalid_registration"],
                reply_markup=cancel_only_keyboard(),
            )
            return True
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if h.state != BotState.REG_FIRST_NAME:
                return True
            updated = h.payload
            draft = dict(updated.get("draft") or {})
            draft["first_name"] = text
            updated["draft"] = draft
            h.set_state(BotState.REG_LAST_NAME, updated)
        client.send_message(
            chat_id,
            "عالی! حالا <b>نام خانوادگی</b> رو بنویس 👇",
            reply_markup=cancel_only_keyboard(),
            parse_mode="HTML",
        )
        return True

    if state == BotState.REG_LAST_NAME:
        if not text or len(text) > 100:
            client.send_message(
                chat_id,
                ERROR_MESSAGES["invalid_registration"],
                reply_markup=cancel_only_keyboard(),
            )
            return True
        offer_contact = False
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if h.state != BotState.REG_LAST_NAME:
                return True
            updated = h.payload
            draft = dict(updated.get("draft") or {})
            draft["last_name"] = text
            updated["draft"] = draft
            members = list(updated.get("members") or [])
            edit_index = updated.get("edit_index")
            offer_contact = _can_offer_share_contact(
                platform, members=members, edit_index=edit_index
            )
            updated["has_reply_keyboard"] = offer_contact
            h.set_state(BotState.REG_PHONE, updated)
        if offer_contact:
            client.send_message(
                chat_id,
                "حالا شمارهٔ موبایل رو بنویس (مثل ۰۹۱۲۳۴۵۶۷۸۹) یا دکمهٔ "
                f"«{REG_SHARE_CONTACT_BUTTON}» رو بزن 👇",
                reply_markup=share_contact_reply_keyboard(REG_SHARE_CONTACT_BUTTON),
            )
        else:
            client.send_message(
                chat_id,
                "شمارهٔ موبایل این نفر رو بنویس؛ مثلاً ۰۹۱۲۳۴۵۶۷۸۹ 👇",
                reply_markup=cancel_only_keyboard(),
            )
        return True

    if state == BotState.REG_PHONE:
        raw_phone = update.contact.phone_number if update.contact is not None else text
        has_reply_keyboard = bool(payload.get("has_reply_keyboard"))
        if not raw_phone:
            markup = (
                share_contact_reply_keyboard(REG_SHARE_CONTACT_BUTTON)
                if has_reply_keyboard
                else cancel_only_keyboard()
            )
            client.send_message(chat_id, ERROR_MESSAGES["invalid_phone"], reply_markup=markup)
            return True
        try:
            normalized_phone = normalize_contact_phone(raw_phone)
        except BotLinkError:
            markup = (
                share_contact_reply_keyboard(REG_SHARE_CONTACT_BUTTON)
                if has_reply_keyboard
                else cancel_only_keyboard()
            )
            client.send_message(chat_id, ERROR_MESSAGES["invalid_phone"], reply_markup=markup)
            return True

        review_payload: dict | None = None
        new_nonce: str | None = None
        remove_kb = False
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if h.state != BotState.REG_PHONE:
                return True
            updated = h.payload
            draft = dict(updated.get("draft") or {})
            members = list(updated.get("members") or [])
            edit_index = updated.get("edit_index")
            remove_kb = bool(updated.get("has_reply_keyboard")) or update.contact is not None
            member_entry = {
                "first_name": str(draft.get("first_name") or ""),
                "last_name": str(draft.get("last_name") or ""),
                "phone": normalized_phone,
            }
            if isinstance(edit_index, int) and 0 <= edit_index < len(members):
                members[edit_index] = member_entry
            else:
                members.append(member_entry)
            updated["members"] = members
            updated["draft"] = {}
            updated["edit_index"] = None
            updated["has_reply_keyboard"] = False
            new_nonce = h.set_state(BotState.REG_REVIEW_GROUP, updated, generate_nonce=True)
            review_payload = updated

        if remove_kb:
            client.send_message(
                chat_id, "شماره ثبت شد ✅", reply_markup=persistent_nav_keyboard()
            )
        assert review_payload is not None and new_nonce is not None
        _send_review_summary(client, chat_id=chat_id, payload=review_payload, nonce=new_nonce)
        return True

    return False


def handle_registration_update(
    session_factory: sessionmaker[Session],
    update: NormalizedUpdate,
    client: BotPlatformClient,
) -> bool:
    """Return True if the update was handled by individual/group registration flows."""
    if update.kind == "callback_query":
        return _handle_callback(session_factory, update, client)
    if update.kind == "message":
        return _handle_message(session_factory, update, client)
    return False
