"""Handlers for atomic linked-guest bot event registration."""

import html

from fastapi import HTTPException
from sqlalchemy.orm import Session, sessionmaker

from app.bot import Platform
from app.bot.clients.base import BotPlatformClient, NormalizedUpdate
from app.bot.fsm import BotState, locked_conversation
from app.bot.handlers.common import answer_callback_safely, send_home_menu
from app.bot.handlers.events import load_open_event_for_bot
from app.bot.keyboards import (
    cancel_only_keyboard,
    group_edit_members_keyboard,
    group_review_keyboard,
)
from app.bot.messages import (
    ERROR_MESSAGES,
    format_event_label,
    format_group_draft_summary,
    format_group_registration_result,
    persian_digits,
)
from app.models import Event, Guest
from app.repositories import bot as bot_repo
from app.schemas.registrations import Member
from app.services.actor import GuestActorContext, active_bot_guest_context
from app.services.bot_links import BotLinkError, normalize_contact_phone
from app.services.registrations import record_campaign_bot_click, register_bot

MAX_GROUP_MEMBERS = 20
MAX_COMPANIONS = MAX_GROUP_MEMBERS - 1


def _resolve_linked_self(
    session: Session, *, platform: Platform, platform_user_id: int
) -> tuple[GuestActorContext | None, Guest | None, str | None]:
    links = bot_repo.active_links_for_platform_user(session, platform, platform_user_id)
    guest_link = next((link for link in links if link.actor_type == "guest"), None)
    if guest_link is None:
        return None, None, "link_required"
    context = active_bot_guest_context(session, guest_link)
    if context is None:
        return None, None, "account_inactive"
    guest = session.get(Guest, context.owner_guest_id)
    if guest is None:
        return None, None, "account_inactive"
    return context, guest, None


def _can_add_more(mode: str, members: list[dict]) -> bool:
    if mode == "group":
        return len(members) < MAX_COMPANIONS
    return False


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
        self_member=dict(payload["self_member"]),
    )
    if mode == "group" and len(members) >= MAX_COMPANIONS:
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
            f"👥 ثبت‌نام خودت و همراهانت برای {event_label} "
            f"(مجموعاً تا {persian_digits(MAX_GROUP_MEMBERS)} نفر)\n\n"
            f"<b>نام کوچک</b> همراه {persian_digits(member_number)} رو بنویس 👇"
        )
    else:
        text = (
            f"👤 ثبت‌نام یک‌نفره برای {event_label}\n\n"
            "اول <b>نام کوچک</b> رو بنویس 👇"
        )
    client.send_message(
        chat_id, text, reply_markup=cancel_only_keyboard(), parse_mode="HTML"
    )


def _error_code(detail: object) -> str:
    if isinstance(detail, str):
        return detail
    if isinstance(detail, dict) and isinstance(detail.get("code"), str):
        return str(detail["code"])
    return "temporary_error"


def _send_registration_result(
    session_factory: sessionmaker[Session],
    client: BotPlatformClient,
    *,
    platform: Platform,
    chat_id: int,
    user_id: int,
    event_id: int,
    event_number: int,
    event_title: str,
    self_member: dict,
    companions: list[dict],
    response: dict,
) -> None:
    summary_text = format_group_registration_result(
        event_number,
        event_title,
        [self_member, *companions],
        [
            {"index": 0, **response["self"]},
            *[
                {**item, "index": item["index"] + 1}
                for item in response["companions"]
            ],
        ],
    )
    with session_factory() as session:
        event = session.get(Event, event_id)
        entry_fee = event.entry_fee if event is not None else 0
    if entry_fee > 0:
        summary_text += (
            "\n\n💳 ثبت‌نام انجام شد؛ می‌تونی الان ورودی خودت رو پرداخت کنی "
            "یا بعداً برگردی."
        )
        if companions:
            summary_text += (
                "\nرسید فقط برای حساب خودت ثبت می‌شه. اگر برای همراهانت هم واریز کردی، "
                "اضافهٔ مبلغ در کیف پولت می‌مونه؛ برای انتقال سهم همراهان به دبیر هشتی "
                "اطلاع بده."
            )
        client.send_message(
            chat_id,
            summary_text,
            reply_markup={
                "inline_keyboard": [
                    [{"text": "💳 پرداخت ورودی من", "callback_data": f"st:event:{event_id}"}],
                    [{"text": "بعداً پرداخت می‌کنم", "callback_data": "mn:home"}],
                ]
            },
        )
        return
    send_home_menu(
        session_factory,
        client,
        platform=platform,
        chat_id=chat_id,
        user_id=user_id,
        prefix=summary_text,
        include_welcome=False,
    )


def _handle_callback(
    session_factory: sessionmaker[Session],
    update: NormalizedUpdate,
    client: BotPlatformClient,
) -> bool:
    if update.chat_id is None or update.from_user_id is None:
        return False
    data = update.callback_data or ""
    if not (data.startswith("rg:") or data.startswith("cp:s:") or data.startswith("cp:g:")):
        return False

    chat_id = update.chat_id
    user_id = update.from_user_id
    platform = update.platform
    parts = data.split(":")

    # Start individual or group registration:
    # rg:single:{eid} | rg:group:{eid} | cp:s:{cid}:{eid} | cp:g:{cid}:{eid}
    is_campaign_reg = len(parts) == 4 and parts[0] == "cp" and parts[1] in {"s", "g"}
    is_regular_reg = len(parts) == 3 and parts[0] == "rg" and parts[1] in {"single", "group"}
    if is_campaign_reg or is_regular_reg:
        if is_campaign_reg:
            if not parts[2].isdecimal() or not parts[3].isdecimal():
                answer_callback_safely(
                    client, update.callback_query_id, ERROR_MESSAGES["stale_button"]
                )
                return True
            campaign_id: int | None = int(parts[2])
            event_id = int(parts[3])
            mode = "single" if parts[1] == "s" else "group"
        else:
            if not parts[2].isdecimal():
                answer_callback_safely(
                    client, update.callback_query_id, ERROR_MESSAGES["stale_button"]
                )
                return True
            campaign_id = None
            event_id = int(parts[2])
            mode = parts[1]
        with session_factory() as session:
            detail, _, error_code = load_open_event_for_bot(session, event_id)
            context, self_guest, link_error = _resolve_linked_self(
                session, platform=platform, platform_user_id=user_id
            )
            if campaign_id is not None and context is not None:
                with session.begin_nested():
                    record_campaign_bot_click(
                        session,
                        campaign_id=campaign_id,
                        guest_id=context.owner_guest_id,
                        platform=platform,
                    )
                session.commit()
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

        if link_error is not None or context is None or self_guest is None:
            answer_callback_safely(client, update.callback_query_id)
            send_home_menu(
                session_factory,
                client,
                platform=platform,
                chat_id=chat_id,
                user_id=user_id,
                prefix=ERROR_MESSAGES.get(
                    link_error or "link_required", ERROR_MESSAGES["link_required"]
                ),
            )
            return True

        self_member = {
            "first_name": self_guest.first_name,
            "last_name": self_guest.last_name,
            "phone": self_guest.phone,
        }
        if mode == "single":
            try:
                with session_factory() as reg_session:
                    response = register_bot(
                        reg_session,
                        event_id,
                        [],
                        context,
                        source=platform,
                        batch_id=f"bot:{platform}:{chat_id}:self:{update.update_id}",
                        campaign_id=campaign_id,
                    )
            except HTTPException as error:
                answer_callback_safely(client, update.callback_query_id)
                send_home_menu(
                    session_factory,
                    client,
                    platform=platform,
                    chat_id=chat_id,
                    user_id=user_id,
                    prefix=ERROR_MESSAGES.get(
                        _error_code(error.detail), ERROR_MESSAGES["temporary_error"]
                    ),
                    include_welcome=False,
                )
                return True
            with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
                h.reset_to_idle()
            answer_callback_safely(client, update.callback_query_id)
            _send_registration_result(
                session_factory,
                client,
                platform=platform,
                chat_id=chat_id,
                user_id=user_id,
                event_id=event_id,
                event_number=int(detail["event_number"]),
                event_title=str(detail["title"]),
                self_member=self_member,
                companions=[],
                response=response,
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
                    "campaign_id": campaign_id,
                    "self_member": self_member,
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
        result_payload: tuple[int, str, dict, list[dict], dict] | None = None

        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if h.state != BotState.REG_REVIEW_GROUP or not h.verify_nonce(nonce):
                stale = True
            else:
                payload = h.payload
                members = list(payload.get("members") or [])
                if not members or len(members) > MAX_COMPANIONS:
                    stale = True
                else:
                    event_id = int(payload["event_id"])
                    event_number = int(payload["event_number"])
                    event_title = str(payload["event_title"])
                    batch_id = f"bot:{platform}:{chat_id}:{nonce}"
                    try:
                        with session_factory() as reg_session:
                            context, self_guest, link_error = _resolve_linked_self(
                                reg_session,
                                platform=platform,
                                platform_user_id=user_id,
                            )
                            if link_error is not None or context is None or self_guest is None:
                                raise HTTPException(
                                    status_code=403, detail=link_error or "link_required"
                                )
                            raw_cid = payload.get("campaign_id")
                            response = register_bot(
                                reg_session,
                                event_id,
                                [
                                    Member(
                                        first_name=str(member["first_name"]),
                                        last_name=str(member["last_name"]),
                                        phone=str(member["phone"]),
                                    )
                                    for member in members
                                ],
                                context,
                                source=platform,
                                batch_id=batch_id,
                                campaign_id=int(raw_cid) if isinstance(raw_cid, int) else None,
                            )
                        result_payload = (
                            event_number,
                            event_title,
                            dict(payload["self_member"]),
                            members,
                            response,
                        )
                    except HTTPException as error:
                        error_code = _error_code(error.detail)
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
        _send_registration_result(
            session_factory,
            client,
            platform=platform,
            chat_id=chat_id,
            user_id=user_id,
            event_id=event_id,
            event_number=result_payload[0],
            event_title=result_payload[1],
            self_member=result_payload[2],
            companions=result_payload[3],
            response=result_payload[4],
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
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if h.state != BotState.REG_LAST_NAME:
                return True
            updated = h.payload
            draft = dict(updated.get("draft") or {})
            draft["last_name"] = text
            updated["draft"] = draft
            updated["has_reply_keyboard"] = False
            h.set_state(BotState.REG_PHONE, updated)
        client.send_message(
            chat_id,
            "شمارهٔ موبایل این همراه رو بنویس؛ مثلاً ۰۹۱۲۳۴۵۶۷۸۹ 👇",
            reply_markup=cancel_only_keyboard(),
        )
        return True

    if state == BotState.REG_PHONE:
        raw_phone = update.contact.phone_number if update.contact is not None else text
        if not raw_phone:
            client.send_message(
                chat_id, ERROR_MESSAGES["invalid_phone"], reply_markup=cancel_only_keyboard()
            )
            return True
        try:
            normalized_phone = normalize_contact_phone(raw_phone)
        except BotLinkError:
            client.send_message(
                chat_id, ERROR_MESSAGES["invalid_phone"], reply_markup=cancel_only_keyboard()
            )
            return True

        review_payload: dict | None = None
        new_nonce: str | None = None
        with locked_conversation(session_factory, platform=platform, chat_id=chat_id) as (_, h):
            if h.state != BotState.REG_PHONE:
                return True
            updated = h.payload
            draft = dict(updated.get("draft") or {})
            members = list(updated.get("members") or [])
            edit_index = updated.get("edit_index")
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
