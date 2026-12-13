from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from test_bot_start_link_handlers import (
    cb_update,
    contact_update,
    inline_callbacks,
    msg_update,
)
from test_management import management_environment  # noqa: F401

from app.bot import Platform
from app.bot.clients.base import parse_bot_api_update
from app.bot.fsm import BotState
from app.bot.messages import ERROR_MESSAGES
from app.bot.router import UpdateResult, process_update
from app.core.database import build_session_factory
from app.models import (
    BotConversation,
    BotLink,
    BotOutbox,
    Event,
    EventCharge,
    EventSecretary,
    Guest,
    Location,
    Registration,
    User,
    Wallet,
)
from app.services import events as events_service


class RecordingPlatformClient:
    def __init__(self, platform: Platform):
        self.platform = platform
        self.messages: list[dict] = []
        self.photos: list[dict] = []
        self.callbacks: list[dict] = []

    def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        reply_markup: dict | None = None,
        parse_mode: str | None = None,
    ) -> int:
        self.messages.append(
            {
                "chat_id": chat_id,
                "text": text,
                "reply_markup": reply_markup,
                "parse_mode": parse_mode,
            }
        )
        return len(self.messages)

    def send_photo(
        self,
        chat_id: int,
        photo: bytes,
        *,
        filename: str = "poster.jpg",
        caption: str | None = None,
        reply_markup: dict | None = None,
    ) -> int:
        self.photos.append(
            {
                "chat_id": chat_id,
                "photo": photo,
                "filename": filename,
                "caption": caption,
                "reply_markup": reply_markup,
            }
        )
        return len(self.photos)

    def edit_message_text(
        self, chat_id: int, message_id: int, text: str, *, reply_markup: dict | None = None
    ) -> None:
        _ = (chat_id, message_id, text, reply_markup)

    def clear_reply_markup(self, chat_id: int, message_id: int) -> None:
        _ = (chat_id, message_id)

    def answer_callback_query(
        self, callback_query_id: str, *, text: str | None = None, show_alert: bool = False
    ) -> None:
        self.callbacks.append(
            {"id": callback_query_id, "text": text, "show_alert": show_alert}
        )

    def download_file(self, file_id: str, *, max_bytes: int = 5 * 1024 * 1024):
        _ = (file_id, max_bytes)
        return b"", None

    def normalize_update(self, raw: object):
        return parse_bot_api_update(self.platform, raw)

    def close(self) -> None:
        pass


class FlowRunner:
    def __init__(self, factory, client: RecordingPlatformClient, chat_id: int, start_uid: int = 1):
        self.factory = factory
        self.client = client
        self.chat_id = chat_id
        self.uid = start_uid

    def _next(self) -> int:
        current = self.uid
        self.uid += 1
        return current

    def msg(self, text: str) -> UpdateResult:
        return process_update(
            self.factory,
            platform=self.client.platform,
            raw_update=msg_update(self._next(), self.chat_id, text),
            client=self.client,
        )

    def cb(self, data: str) -> UpdateResult:
        return process_update(
            self.factory,
            platform=self.client.platform,
            raw_update=cb_update(self._next(), self.chat_id, data),
            client=self.client,
        )

    def contact(self, phone: str, *, contact_user_id: int | None = None) -> UpdateResult:
        owner = self.chat_id if contact_user_id is None else contact_user_id
        return process_update(
            self.factory,
            platform=self.client.platform,
            raw_update=contact_update(self._next(), self.chat_id, owner, phone),
            client=self.client,
        )


def _find_cb(message: dict, prefix: str) -> str:
    matches = [cb for cb in inline_callbacks(message) if cb.startswith(prefix)]
    assert len(matches) == 1, f"Expected 1 callback with prefix {prefix!r}, got {matches}"
    return matches[0]


def test_events_list_filtering_empty_state_and_public_detail_with_poster(
    management_environment,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    monkeypatch.setattr(events_service, "POSTER_DIR", tmp_path)
    from app.bot.handlers import events as bot_events_handler

    monkeypatch.setattr(bot_events_handler, "POSTER_DIR", tmp_path)

    client = RecordingPlatformClient("telegram")
    bot = FlowRunner(factory, client, chat_id=4001)

    with factory() as session, session.begin():
        viewer = Guest(first_name="بیننده", last_name="هشتی", phone="09120004001")
        session.add(viewer)
        session.flush()
        session.add_all(
            [
                Wallet(guest_id=viewer.id, balance=0),
                BotLink(
                    platform="telegram",
                    platform_user_id=4001,
                    platform_chat_id=4001,
                    actor_type="guest",
                    guest_id=viewer.id,
                    linked_via="share_contact",
                ),
            ]
        )

    # 1) Empty open-events state works for a linked account.
    assert bot.cb("ev:list") == UpdateResult.PROCESSED
    assert client.messages[-1]["text"] == ERROR_MESSAGES["no_open_events"]

    # 2) Seed open upcoming, closed upcoming, cancelled, historical, and past events.
    tehran_today = datetime.now(ZoneInfo("Asia/Tehran")).date()
    future_date = tehran_today + timedelta(days=5)
    past_date = tehran_today - timedelta(days=2)

    poster_file = tmp_path / "sample_poster.jpg"
    poster_file.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg-bytes")

    with factory() as session, session.begin():
        loc = Location(title="کافه هشتی", address="خیابان ولیعصر")
        session.add(loc)
        session.flush()

        secretary = User(
            username="sec_secret",
            password_hash="x",
            full_name="دبیر محرمانه تست",
            role="super_admin",
            is_active=True,
        )
        session.add(secretary)
        session.flush()

        open_ev = Event(
            event_number=101,
            title="هشتی باز پیش‌رو",
            description="در این هشتی دربارهٔ تجربهٔ گفتگو و هم‌نشینی صحبت می‌کنیم.",
            time_mode="exact",
            event_date=future_date,
            start_time=time(18, 30),
            location_mode="exact",
            location_id=loc.id,
            entry_fee=150000,
            public_note="ورود برای علاقه‌مندان آزاد است",
            poster_path="sample_poster.jpg",
            registration_status="open",
            is_cancelled=False,
            is_historical_import=False,
        )
        open_tbd_ev = Event(
            event_number=102,
            title="هشتی تقریبی",
            time_mode="approximate",
            time_text="اواخر مهر",
            location_mode="tba",
            entry_fee=0,
            registration_status="open",
            is_cancelled=False,
            is_historical_import=False,
        )
        closed_ev = Event(
            event_number=103,
            title="هشتی بسته",
            time_mode="exact",
            event_date=future_date,
            start_time=time(19, 0),
            location_mode="tba",
            registration_status="closed",
            is_cancelled=False,
            is_historical_import=False,
        )
        cancelled_ev = Event(
            event_number=104,
            title="هشتی لغوشده",
            time_mode="exact",
            event_date=future_date,
            start_time=time(19, 0),
            location_mode="tba",
            registration_status="open",
            is_cancelled=True,
            is_historical_import=False,
        )
        historical_ev = Event(
            event_number=105,
            title="هشتی آرشیوی",
            time_mode="exact",
            event_date=future_date,
            start_time=time(19, 0),
            location_mode="tba",
            registration_status="open",
            is_cancelled=False,
            is_historical_import=True,
        )
        past_ev = Event(
            event_number=106,
            title="هشتی گذشته",
            time_mode="exact",
            event_date=past_date,
            start_time=time(18, 0),
            location_mode="tba",
            registration_status="open",
            is_cancelled=False,
            is_historical_import=False,
        )
        session.add_all([open_ev, open_tbd_ev, closed_ev, cancelled_ev, historical_ev, past_ev])
        session.flush()
        session.add(EventSecretary(event_id=open_ev.id, user_id=secretary.id))
        open_id, open_tbd_id, closed_id, cancelled_id = (
            open_ev.id,
            open_tbd_ev.id,
            closed_ev.id,
            cancelled_ev.id,
        )

    # 3) /hashti lists ONLY open upcoming events.
    assert bot.msg("/hashti") == UpdateResult.PROCESSED
    list_cbs = inline_callbacks(client.messages[-1])
    assert f"ev:show:{open_id}" in list_cbs
    assert f"ev:show:{open_tbd_id}" in list_cbs
    assert f"ev:show:{closed_id}" not in list_cbs
    assert f"ev:show:{cancelled_id}" not in list_cbs

    # 4) Event detail with poster uses send_photo, shows description, and hides secretary info.
    assert bot.cb(f"ev:show:{open_id}") == UpdateResult.PROCESSED
    assert len(client.photos) == 1
    photo_msg = client.photos[0]
    assert photo_msg["photo"] == b"\xff\xd8\xff\xe0fake-jpeg-bytes"
    assert "هشتی ۱۰۱ — هشتی باز پیش‌رو" in photo_msg["caption"]
    assert "کافه هشتی — خیابان ولیعصر" in photo_msg["caption"]
    assert "۱۵۰٬۰۰۰ تومان" in photo_msg["caption"]
    assert "دربارهٔ تجربهٔ گفتگو" in photo_msg["caption"]
    assert "دبیر محرمانه تست" not in photo_msg["caption"]
    assert {f"rg:single:{open_id}", f"rg:group:{open_id}", "ev:list"} == inline_callbacks(
        photo_msg
    )

    # 4b) Help and restart work without an extra menu message.
    assert bot.cb("hl:show") == UpdateResult.PROCESSED
    assert "راهنمای استفاده از ربات هشتی" in client.messages[-1]["text"]
    photo_count = len(client.photos)
    assert bot.msg("🔄 شروع مجدد") == UpdateResult.PROCESSED
    assert len(client.photos) == photo_count + 1
    assert client.photos[-1]["filename"] == "welcome.jpg"
    assert "به ربات هشتی خوش اومدی" in client.photos[-1]["caption"]
    assert bot.msg("📅 هشتی‌های آینده") == UpdateResult.PROCESSED
    assert f"ev:show:{open_id}" in inline_callbacks(client.messages[-1])
    assert bot.msg("📅 رویدادهای باز") == UpdateResult.PROCESSED
    assert f"ev:show:{open_id}" in inline_callbacks(client.messages[-1])
    assert bot.msg("/events") == UpdateResult.PROCESSED
    assert bot.msg("/event") == UpdateResult.PROCESSED

    # 5) Event detail without poster uses send_message with approximate time / TBD location.
    assert bot.cb(f"ev:show:{open_tbd_id}") == UpdateResult.PROCESSED
    assert "زمان: اواخر مهر" in client.messages[-1]["text"]
    assert "مکان: اعلام بعدی" in client.messages[-1]["text"]

    # 6) Stale click on closed or cancelled event returns clear Persian errors.
    bot.cb(f"ev:show:{closed_id}")
    assert ERROR_MESSAGES["registration_closed"] in client.messages[-1]["text"]
    bot.cb(f"ev:show:{cancelled_id}")
    assert ERROR_MESSAGES["event_cancelled"] in client.messages[-1]["text"]


def test_individual_registration_requires_link_and_uses_linked_profile(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    client = RecordingPlatformClient("telegram")
    chat_id = 4100
    bot = FlowRunner(factory, client, chat_id=chat_id, start_uid=10)

    future_date = date.today() + timedelta(days=7)
    with factory() as session, session.begin():
        admin = User(
            username="admin_ind",
            password_hash="x",
            full_name="مدیر کل",
            role="super_admin",
            is_active=True,
        )
        session.add(admin)
        session.flush()
        staff_link = BotLink(
            platform="telegram",
            platform_user_id=99001,
            platform_chat_id=99001,
            actor_type="user",
            user_id=admin.id,
            linked_via="web_token",
        )
        existing_guest = Guest(first_name="نام‌اصلی", last_name="موجود", phone="09121112233")
        ev = Event(
            event_number=201,
            title="هشتی فردی",
            entry_fee=100_000,
            time_mode="exact",
            event_date=future_date,
            start_time=time(17, 0),
            location_mode="tba",
            registration_status="open",
        )
        session.add_all([staff_link, existing_guest, ev])
        session.flush()
        session.add(Wallet(guest_id=existing_guest.id, balance=0))
        event_id = ev.id
        existing_guest_id = existing_guest.id
        staff_link_id = staff_link.id

    # Registration is unavailable until the bot account is linked.
    bot.cb(f"rg:single:{event_id}")
    assert "شمارهٔ خودت رو با دکمهٔ پایین بفرست" in client.messages[-1]["text"]
    assert "ev:list" not in inline_callbacks(client.messages[-1])

    with factory() as session, session.begin():
        session.add(
            BotLink(
                platform="telegram",
                platform_user_id=chat_id,
                platform_chat_id=chat_id,
                actor_type="guest",
                guest_id=existing_guest_id,
                linked_via="share_contact",
            )
        )

    # The linked profile is registered immediately; no name or phone is requested again.
    bot.cb(f"rg:single:{event_id}")
    assert "ثبت‌نام با موفقیت انجام شد" in client.messages[-1]["text"]
    assert "به ربات هشتی خوش اومدی" not in client.messages[-1]["text"]
    assert f"st:event:{event_id}" in inline_callbacks(client.messages[-1])
    assert "mn:home" in inline_callbacks(client.messages[-1])

    # Verify DB invariants: source=telegram, linked identity preserved, and one staff outbox.
    with factory() as session:
        regs = session.scalars(select(Registration).where(Registration.event_id == event_id)).all()
        assert len(regs) == 1
        assert regs[0].guest_id == existing_guest_id
        assert regs[0].source == "telegram"
        assert regs[0].status == "active"
        assert regs[0].attendance == "pending"

        guest = session.get(Guest, existing_guest_id)
        assert guest is not None
        assert guest.first_name == "نام‌اصلی"
        assert guest.last_name == "موجود"

        outboxes = session.scalars(
            select(BotOutbox).where(BotOutbox.event_type == "registration_created")
        ).all()
        assert len(outboxes) == 1
        assert outboxes[0].dedup_key == (
            f"reg_batch:bot:telegram:{chat_id}:self:11:{staff_link_id}"
        )

        conv = session.scalar(
            select(BotConversation).where(
                BotConversation.platform == "telegram", BotConversation.chat_id == chat_id
            )
        )
        assert conv is not None and conv.state == BotState.IDLE

    # Repeating the action is a successful no-op and never creates another registration/outbox.
    bot.cb(f"rg:single:{event_id}")
    assert "از قبل ثبت‌نام شده بود" in client.messages[-1]["text"]
    with factory() as session:
        reg_rows = session.scalars(
            select(Registration).where(Registration.event_id == event_id)
        ).all()
        assert len(reg_rows) == 1
        outbox_rows = session.scalars(
            select(BotOutbox).where(BotOutbox.event_type == "registration_created")
        ).all()
        assert len(outbox_rows) == 1

    # A cancelled registration is never silently reactivated and returns a clear message.
    with factory() as session, session.begin():
        registration = session.scalar(
            select(Registration).where(Registration.event_id == event_id)
        )
        assert registration is not None
        registration.status = "cancelled"
    bot.cb(f"rg:single:{event_id}")
    assert ERROR_MESSAGES["registration_cancelled"] in client.messages[-1]["text"]
    with factory() as session:
        registration = session.scalar(
            select(Registration).where(Registration.event_id == event_id)
        )
        assert registration is not None and registration.status == "cancelled"
        assert session.scalar(
            select(func.count()).select_from(BotOutbox).where(
                BotOutbox.event_type == "registration_created"
            )
        ) == 1

    # A stale click after registration closes is rejected before any write.
    with factory() as session, session.begin():
        event = session.get(Event, event_id)
        assert event is not None
        event.registration_status = "closed"
    bot.cb(f"rg:single:{event_id}")
    assert ERROR_MESSAGES["registration_closed"] in client.messages[-1]["text"]


def test_group_registration_edit_delete_limit_partial_error_cancel_and_expiry(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    client = RecordingPlatformClient("bale")
    chat_id = 5200
    bot = FlowRunner(factory, client, chat_id=chat_id, start_uid=100)

    future_date = date.today() + timedelta(days=10)
    with factory() as session, session.begin():
        admin = User(
            username="admin_grp",
            password_hash="x",
            full_name="مدیر کل بله",
            role="super_admin",
            is_active=True,
        )
        session.add(admin)
        session.flush()
        staff_link = BotLink(
            platform="bale",
            platform_user_id=88001,
            platform_chat_id=88001,
            actor_type="user",
            user_id=admin.id,
            linked_via="web_token",
        )
        ev = Event(
            event_number=301,
            title="هشتی گروهی بله",
            entry_fee=150_000,
            time_mode="exact",
            event_date=future_date,
            start_time=time(16, 0),
            location_mode="tba",
            registration_status="open",
        )
        self_guest = Guest(first_name="کاربر", last_name="اصلی", phone="09120000001")
        pre_guest = Guest(first_name="تکراری", last_name="قبلی", phone="09120000099")
        session.add_all([staff_link, ev, self_guest, pre_guest])
        session.flush()
        session.add_all(
            [
                Wallet(guest_id=self_guest.id, balance=0),
                Wallet(guest_id=pre_guest.id, balance=0),
                BotLink(
                    platform="bale",
                    platform_user_id=chat_id,
                    platform_chat_id=chat_id,
                    actor_type="guest",
                    guest_id=self_guest.id,
                    linked_via="share_contact",
                ),
            ]
        )
        session.add(
            Registration(
                event_id=ev.id,
                guest_id=pre_guest.id,
                status="active",
                attendance="pending",
                source="public",
            )
        )
        event_id = ev.id

    # 1) Self is implicit; collect companions, edit/delete, then submit atomically.
    bot.cb(f"rg:group:{event_id}")
    # Companion 1 with invalid phone first, then Persian digits manual phone.
    bot.msg("سارا")
    bot.msg("احمدی")
    bot.msg("12345")
    assert ERROR_MESSAGES["invalid_phone"] in client.messages[-1]["text"]
    bot.msg("۰۹۱۲۳۳۳۴۴۰۱")

    # Member 2
    bot.cb(_find_cb(client.messages[-1], "rg:add:"))
    bot.msg("امیر")
    bot.msg("قدیمی")
    # Member 2 should NOT get Share Contact reply keyboard.
    assert "keyboard" not in (client.messages[-1]["reply_markup"] or {})
    bot.msg("09123334402")

    # Member 3 (to be deleted)
    bot.cb(_find_cb(client.messages[-1], "rg:add:"))
    bot.msg("حذفی")
    bot.msg("تست")
    bot.msg("09123334403")

    # Edit member #2 (index 1)
    bot.cb(_find_cb(client.messages[-1], "rg:edit:"))
    bot.cb(_find_cb(client.messages[-1], "rg:edt:1:"))
    bot.msg("امیررضا")
    bot.msg("ویرایش‌شده")
    bot.msg("09123334422")
    assert "امیررضا ویرایش‌شده — ۰۹۱۲۳۳۳۴۴۲۲" in client.messages[-1]["text"]

    # Delete member #3 (index 2)
    bot.cb(_find_cb(client.messages[-1], "rg:edit:"))
    bot.cb(_find_cb(client.messages[-1], "rg:del:2:"))
    assert "حذفی" not in client.messages[-1]["text"]

    # An already-registered companion is a successful no-op, not a partial failure.
    bot.cb(_find_cb(client.messages[-1], "rg:add:"))
    bot.msg("مهدی")
    bot.msg("تکراری")
    bot.msg("09120000099")

    # Submit group
    bot.cb(_find_cb(client.messages[-1], "rg:sub:"))
    result_text = client.messages[-1]["text"]
    assert "به ربات هشتی خوش اومدی" not in result_text
    assert f"st:event:{event_id}" in inline_callbacks(client.messages[-1])
    assert "رسید فقط برای حساب خودت ثبت می‌شه" in result_text
    assert "برای انتقال سهم همراهان به دبیر هشتی اطلاع بده" in result_text
    assert "✅ سارا احمدی (۰۹۱۲۳۳۳۴۴۰۱)" in result_text
    assert "✅ امیررضا ویرایش‌شده (۰۹۱۲۳۳۳۴۴۲۲)" in result_text
    assert "✅ مهدی تکراری (۰۹۱۲۰۰۰۰۰۹۹): از قبل ثبت‌نام شده بود." in result_text
    assert "✅ کاربر اصلی (۰۹۱۲۰۰۰۰۰۰۱)" in result_text

    # Verify DB: self + 2 new companions are created in one transaction and one batch.
    with factory() as session:
        bale_regs = session.scalars(
            select(Registration).where(
                Registration.event_id == event_id, Registration.source == "bale"
            )
        ).all()
        assert len(bale_regs) == 3
        outboxes = session.scalars(
            select(BotOutbox).where(BotOutbox.event_type == "registration_created")
        ).all()
        assert len(outboxes) == 1
        assert len(outboxes[0].payload_json["members"]) == 3
        assert outboxes[0].payload_json["source"] == "bale"
        assert outboxes[0].payload_json["active_count"] == 4
        assert session.scalar(
            select(func.count()).select_from(EventCharge).where(
                EventCharge.type == "entry",
                EventCharge.amount == 150_000,
            )
        ) == 3

    # Group payment still belongs to the linked owner and targets this exact event.
    bot.cb(f"st:event:{event_id}")
    finance_message = client.messages[-1]
    assert "ماندهٔ بدهی: ۱۵۰٬۰۰۰ تومان" in finance_message["text"]
    assert f"py:receipt:{event_id}" in inline_callbacks(finance_message)

    # 2) Verify the site-aligned 20-person total cap (self + 19 companions).
    bot.cb(f"rg:group:{event_id}")
    for i in range(19):
        if i > 0:
            bot.cb(_find_cb(client.messages[-1], "rg:add:"))
        bot.msg(f"نفر{i + 1}")
        bot.msg("گروهی")
        bot.msg(f"091299900{i:02d}")

    cap_review = client.messages[-1]
    assert not any(cb.startswith("rg:add:") for cb in inline_callbacks(cap_review))
    cap_nonce = _find_cb(cap_review, "rg:sub:").split(":")[2]
    # Direct attempt to bypass the cap via crafted callback is blocked.
    bot.cb(f"rg:add:{cap_nonce}")
    assert "تا ۲۰ نفر" in (client.callbacks[-1]["text"] or "")

    # Cancel wipes draft cleanly without inserting registrations.
    bot.cb("fl:cancel")
    with factory() as session:
        bale_regs = session.scalars(
            select(Registration).where(
                Registration.event_id == event_id, Registration.source == "bale"
            )
        ).all()
        assert len(bale_regs) == 3

    # 3) Expired flow mid-registration notifies flow_expired and resets to IDLE.
    bot.cb(f"rg:group:{event_id}")
    with factory() as session, session.begin():
        conv = session.scalar(
            select(BotConversation).where(
                BotConversation.platform == "bale", BotConversation.chat_id == chat_id
            )
        )
        assert conv is not None
        conv.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    bot.msg("علی")
    assert any(ERROR_MESSAGES["flow_expired"] in m["text"] for m in client.messages[-2:])

    # 4) Event closed mid-flow before submit returns registration_closed and resets to IDLE.
    bot.cb(f"rg:group:{event_id}")
    bot.msg("رضا")
    bot.msg("حسینی")
    bot.msg("09127778899")
    closing_sub_cb = _find_cb(client.messages[-1], "rg:sub:")
    with factory() as session, session.begin():
        ev_row = session.get(Event, event_id)
        assert ev_row is not None
        ev_row.registration_status = "closed"
    bot.cb(closing_sub_cb)
    assert ERROR_MESSAGES["registration_closed"] in client.messages[-1]["text"]

    # 5) Event cancellation mid-flow is reported distinctly and leaves no partial group.
    with factory() as session, session.begin():
        ev_row = session.get(Event, event_id)
        assert ev_row is not None
        ev_row.registration_status = "open"
    bot.cb(f"rg:group:{event_id}")
    bot.msg("لغو")
    bot.msg("میانی")
    bot.msg("09127778900")
    cancelled_sub_cb = _find_cb(client.messages[-1], "rg:sub:")
    with factory() as session, session.begin():
        ev_row = session.get(Event, event_id)
        assert ev_row is not None
        ev_row.is_cancelled = True
    bot.cb(cancelled_sub_cb)
    assert ERROR_MESSAGES["event_cancelled"] in client.messages[-1]["text"]
    with factory() as session:
        assert session.scalar(
            select(func.count()).select_from(Registration).where(
                Registration.event_id == event_id,
                Registration.source == "bale",
            )
        ) == 3
