"""PostgreSQL tests for campaign audience, preview/confirm, dispatch, retry, and attribution."""

from datetime import UTC, date, datetime, time, timedelta
from io import BytesIO
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import select
from test_management import ORIGIN, login, management_environment, write_headers  # noqa: F401

from app.bot.clients.base import BotDeliveryError
from app.bot.router import UpdateResult, process_update
from app.core.database import build_session_factory
from app.main import create_app
from app.models import (
    BotLink,
    CampaignAttempt,
    CampaignDelivery,
    Event,
    EventCharge,
    Guest,
    GuestAccount,
    GuestInterestTag,
    InterestTag,
    Registration,
    User,
    Wallet,
)
from app.seed import bootstrap_admin
from app.services import campaigns as campaigns_service
from app.services.auth import hash_password
from app.services.campaign_dispatch import (
    dispatch_bot_campaign_messages,
    dispatch_sms_campaign_messages,
    reconcile_campaign_sms_statuses,
)
from app.services.kavenegar import SmsResult


def _jpeg_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (32, 32), color=(20, 60, 120)).save(buf, format="JPEG")
    return buf.getvalue()


class SpyBotClient:
    def __init__(self, platform: str):
        self.platform = platform
        self.sent_messages: list[dict] = []
        self.sent_photos: list[dict] = []
        self.fail_by_chat: dict[int, list[Exception | None]] = {}
        self._msg_id = 500

    def send_message(self, chat_id: int, text: str, *, reply_markup=None, parse_mode=None) -> int:
        self._maybe_fail(chat_id)
        self._msg_id += 1
        self.sent_messages.append(
            {
                "chat_id": chat_id,
                "text": text,
                "reply_markup": reply_markup,
                "parse_mode": parse_mode,
            }
        )
        return self._msg_id

    def send_photo_with_file_id(
        self,
        chat_id: int,
        *,
        photo=None,
        photo_file_id=None,
        filename="poster.jpg",
        caption=None,
        reply_markup=None,
        parse_mode=None,
    ) -> tuple[int, str | None]:
        self._maybe_fail(chat_id)
        self._msg_id += 1
        fid = photo_file_id or f"{self.platform}_fid_{self._msg_id}"
        self.sent_photos.append(
            {
                "chat_id": chat_id,
                "uploaded_bytes": photo is not None,
                "photo_file_id": photo_file_id,
                "caption": caption,
                "reply_markup": reply_markup,
                "parse_mode": parse_mode,
            }
        )
        return self._msg_id, fid

    def send_photo(self, chat_id: int, photo: bytes, **kwargs) -> int:
        mid, _ = self.send_photo_with_file_id(chat_id, photo=photo, **kwargs)
        return mid

    def clear_reply_markup(self, chat_id: int, message_id: int) -> None:
        return None

    def answer_callback_query(self, callback_query_id: str, **kwargs) -> None:
        return None

    def normalize_update(self, raw: object):
        from app.bot.clients.base import parse_bot_api_update

        return parse_bot_api_update(self.platform, raw)

    def _maybe_fail(self, chat_id: int) -> None:
        queue = self.fail_by_chat.get(chat_id)
        if queue:
            err = queue.pop(0)
            if err is not None:
                raise err


class SpyKavenegarClient:
    def __init__(self):
        self.sent: list[dict] = []
        self.status_by_id: dict[str, SmsResult] = {}
        self.status_by_local: dict[int, SmsResult] = {}
        self._counter = 9000

    def send_sms(self, *, local_id: int, receptor: str, message: str) -> SmsResult:
        self._counter += 1
        mid = str(self._counter)
        self.sent.append({"local_id": local_id, "receptor": receptor, "message": message})
        return SmsResult(message_id=mid, provider_status=5)

    def get_status(
        self, *, message_id: str | None = None, local_id: int | None = None
    ) -> SmsResult:
        if message_id is not None and message_id in self.status_by_id:
            return self.status_by_id[message_id]
        if local_id is not None and local_id in self.status_by_local:
            return self.status_by_local[local_id]
        return SmsResult(message_id=message_id, provider_status=10)


def _setup_campaign_fixture(engine, settings, tmp_path, monkeypatch):
    poster_dir = tmp_path / "posters"
    poster_dir.mkdir(parents=True, exist_ok=True)
    (poster_dir / "ev42.jpg").write_bytes(_jpeg_bytes())
    monkeypatch.setattr(campaigns_service, "uploads_root", lambda: tmp_path)

    enabled_settings = settings.model_copy(
        update={
            "telegram_bot_enabled": True,
            "telegram_bot_token": SecretStr("123:tg-token"),
            "telegram_bot_username": "hashti_test_bot",
            "bale_bot_enabled": True,
            "bale_bot_token": SecretStr("456:bale-token"),
            "bale_bot_username": "hashti_bale_bot",
            "bale_webhook_secret": SecretStr("s" * 40),
            "kavenegar_enabled": True,
            "kavenegar_api_key": SecretStr("kav-key"),
        }
    )

    factory = build_session_factory(engine)
    with factory() as session:
        bootstrap_admin(
            session, username="boss", full_name="مدیر هشتی", password="boss-password-123"
        )
    with factory() as session, session.begin():
        sec = User(
            username="sec1",
            password_hash=hash_password("sec1-password-123", enabled_settings),
            full_name="دبیر یک",
            role="secretary",
            is_active=True,
        )
        tag_cinema = InterestTag(name="سینما")
        tag_music = InterestTag(name="موسیقی")
        ev_old = Event(
            event_number=41,
            title="هشتی قبلی",
            time_mode="exact",
            event_date=date.today() - timedelta(days=10),
            start_time=time(18, 0),
            location_mode="tba",
            entry_fee=50_000,
            registration_status="closed",
        )
        ev_target = Event(
            event_number=42,
            title="شب سینما",
            description="اکران فیلم و گفت‌وگوی آزاد درباره سینمای معاصر",
            hosts="سارا و امیر",
            public_note="پذیرایی چای و کیک برقرار است",
            poster_path="ev42.jpg",
            time_mode="exact",
            event_date=date.today() + timedelta(days=5),
            start_time=time(19, 0),
            location_mode="approximate",
            location_text="محدوده ولیعصر",
            entry_fee=100_000,
            registration_status="open",
        )
        g_tg = Guest(first_name="سارا", last_name="احمدی", phone="09120001001", age=27, gender="زن")
        g_bale = Guest(
            first_name="علی", last_name="رضایی", phone="09120001002", age=32, gender="مرد"
        )
        g_sms = Guest(
            first_name="نگار", last_name="کریمی", phone="09120001003", age=24, gender="زن"
        )
        g_reg = Guest(
            first_name="امیر", last_name="حسینی", phone="09120001004", age=30, gender="مرد"
        )
        session.add_all([sec, tag_cinema, tag_music, ev_old, ev_target, g_tg, g_bale, g_sms, g_reg])
        session.flush()

        session.add_all(
            [
                Wallet(guest_id=g_tg.id, balance=50_000),
                Wallet(guest_id=g_bale.id, balance=0),
                Wallet(guest_id=g_sms.id, balance=0),
                Wallet(guest_id=g_reg.id, balance=0),
                GuestInterestTag(guest_id=g_tg.id, tag_id=tag_cinema.id),
                GuestInterestTag(guest_id=g_bale.id, tag_id=tag_cinema.id),
                GuestInterestTag(guest_id=g_sms.id, tag_id=tag_music.id),
                BotLink(
                    platform="telegram",
                    platform_user_id=1001,
                    platform_chat_id=1001,
                    actor_type="guest",
                    guest_id=g_tg.id,
                    linked_via="share_contact",
                ),
                BotLink(
                    platform="telegram",
                    platform_user_id=1002,
                    platform_chat_id=1002,
                    actor_type="guest",
                    guest_id=g_bale.id,
                    linked_via="share_contact",
                ),
                BotLink(
                    platform="bale",
                    platform_user_id=2002,
                    platform_chat_id=2002,
                    actor_type="guest",
                    guest_id=g_bale.id,
                    linked_via="web_token",
                ),
                GuestAccount(
                    guest_id=g_sms.id,
                    phone=g_sms.phone,
                    password_hash=hash_password("guest-password-123", enabled_settings),
                    is_active=True,
                ),
            ]
        )
        # g_tg attended ev_old; g_bale owes money on ev_old; g_reg already registered in ev_target
        reg_old_tg = Registration(
            event_id=ev_old.id,
            guest_id=g_tg.id,
            status="active",
            attendance="present",
            source="public",
        )
        reg_old_bale = Registration(
            event_id=ev_old.id,
            guest_id=g_bale.id,
            status="active",
            attendance="present",
            source="public",
        )
        reg_target_existing = Registration(
            event_id=ev_target.id,
            guest_id=g_reg.id,
            status="active",
            attendance="pending",
            source="public",
        )
        session.add_all([reg_old_tg, reg_old_bale, reg_target_existing])
        session.flush()
        session.add(
            EventCharge(
                registration_id=reg_old_bale.id, type="entry", description="ورودی", amount=50_000
            )
        )
        ids = {
            "tag_cinema": tag_cinema.id,
            "ev_old": ev_old.id,
            "ev_target": ev_target.id,
            "g_tg": g_tg.id,
            "g_bale": g_bale.id,
            "g_sms": g_sms.id,
            "g_reg": g_reg.id,
        }
    return enabled_settings, factory, ids


def test_audience_filters_smart_select_and_secretary_access(
    management_environment,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    engine, settings = management_environment
    enabled_settings, _, ids = _setup_campaign_fixture(engine, settings, tmp_path, monkeypatch)
    app = create_app(enabled_settings)

    with TestClient(app, base_url=ORIGIN) as sec_client:
        login(sec_client, "sec1", "sec1-password-123")
        # Secretary has full campaign access (defaults + audience)
        defaults = sec_client.get("/api/admin/campaigns/defaults")
        assert defaults.status_code == 200
        assert defaults.json()["enabled_channels"] == {"telegram": True, "bale": True, "sms": True}

        # Exclude registered hides g_reg
        res = sec_client.get(
            f"/api/admin/campaigns/audience?target_event_id={ids['ev_target']}&exclude_registered=true"
        )
        assert res.status_code == 200
        returned_ids = {item["guest_id"] for item in res.json()["items"]}
        assert returned_ids == {ids["g_tg"], ids["g_bale"], ids["g_sms"]}

        # Filter by cinema tag + debtor -> only g_bale
        res_debtor = sec_client.get(
            f"/api/admin/campaigns/audience?interest_tag_ids={ids['tag_cinema']}&finance_filter=debtor"
        )
        assert [i["guest_id"] for i in res_debtor.json()["items"]] == [ids["g_bale"]]

        # Channel availability matrix for sms_only: g_sms and g_reg (both lack bot links)
        res_sms = sec_client.get("/api/admin/campaigns/audience?channel_filter=sms_only")
        items = res_sms.json()["items"]
        assert {i["guest_id"] for i in items} == {ids["g_sms"], ids["g_reg"]}
        by_id = {i["guest_id"]: i for i in items}
        assert by_id[ids["g_sms"]]["channels"] == {"telegram": False, "bale": False, "sms": True}

        # Smart select chooses Telegram for g_tg & g_bale, SMS for g_sms
        smart = sec_client.post(
            "/api/admin/campaigns/audience/select",
            headers=write_headers(sec_client),
            json={
                "mode": "smart",
                "target_event_id": ids["ev_target"],
                "exclude_registered": True,
            },
        )
        assert smart.status_code == 200
        picked = {(item["guest_id"], item["channel"]) for item in smart.json()["items"]}
        assert picked == {
            (ids["g_tg"], "telegram"),
            (ids["g_bale"], "telegram"),
            (ids["g_sms"], "sms"),
        }


def test_campaign_preview_dispatch_file_id_cache_retry_and_conversion(
    management_environment,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    engine, settings = management_environment
    enabled_settings, factory, ids = _setup_campaign_fixture(
        engine, settings, tmp_path, monkeypatch
    )
    app = create_app(enabled_settings)

    with TestClient(app, base_url=ORIGIN) as admin_client:
        login(admin_client, "boss", "boss-password-123")

        # Unavailable channel rejected (g_sms has no telegram)
        bad = admin_client.post(
            "/api/admin/campaigns/previews",
            headers=write_headers(admin_client),
            json={
                "title": "بد",
                "kind": "general",
                "message_template": "سلام {نام}",
                "selections": [{"guest_id": ids["g_sms"], "channel": "telegram"}],
            },
        )
        assert bad.status_code == 422
        assert bad.json()["detail"] == "channel_unavailable"

        # Valid event_invite preview with poster + separate SMS text
        preview = admin_client.post(
            "/api/admin/campaigns/previews",
            headers=write_headers(admin_client),
            json={
                "title": "دعوت شب سینما",
                "kind": "event_invite",
                "target_event_id": ids["ev_target"],
                "include_poster": True,
                "include_register_buttons": True,
                "message_template": "سلام {نام}، دعوت به **{هشتی}**!\n\n{جزئیات_هشتی}",
                "sms_template": "سلام {نام}، ثبت‌نام: {لینک_هشتی}",
                "selections": [
                    {"guest_id": ids["g_tg"], "channel": "telegram"},
                    {"guest_id": ids["g_bale"], "channel": "telegram"},
                    {"guest_id": ids["g_bale"], "channel": "bale"},
                    {"guest_id": ids["g_sms"], "channel": "sms"},
                ],
            },
        )
        assert preview.status_code == 201
        pdata = preview.json()
        camp_id = pdata["campaign_id"]
        assert pdata["recipient_count"] == 3
        assert pdata["delivery_count"] == 4
        assert pdata["warnings"]["multi_channel_guest_count"] == 1
        assert "اکران فیلم و گفت‌وگوی آزاد" in pdata["sample_bot"]["body_text"]
        assert "میزبانان: سارا و امیر" in pdata["sample_bot"]["body_text"]
        assert "پذیرایی چای و کیک برقرار است" in pdata["sample_bot"]["body_text"]
        assert f"/events/{ids['ev_target']}?c={camp_id}" in pdata["sample_sms"]["body_text"]

        # Confirm queues all 4 deliveries
        confirm = admin_client.post(
            f"/api/admin/campaigns/{camp_id}/confirm",
            headers=write_headers(admin_client),
        )
        assert confirm.status_code == 200
        assert confirm.json()["stats"]["queued"] == 4

        # Second confirm rejected
        dup = admin_client.post(
            f"/api/admin/campaigns/{camp_id}/confirm",
            headers=write_headers(admin_client),
        )
        assert dup.status_code == 409

        # Dispatch bots: first TG (chat 1001) uploads poster bytes & caches file_id;
        # second TG (chat 1002) hits 429 first -> requeues -> succeeds using cached file_id!
        # Bale (chat 2002) fails with retryable 500 -> later manually retried!
        tg_client = SpyBotClient("telegram")
        bale_client = SpyBotClient("bale")
        tg_client.fail_by_chat[1002] = [
            BotDeliveryError("rate_limit", permanent=False, status_code=429, retry_after_seconds=2)
        ]
        bale_client.fail_by_chat[2002] = [
            BotDeliveryError("server_err", permanent=True, status_code=500)
        ]

        now = datetime.now(UTC)
        res1 = dispatch_bot_campaign_messages(
            factory,
            settings=enabled_settings,
            clients={"telegram": tg_client, "bale": bale_client},
            sleep_fn=lambda _: None,
            now_fn=lambda: now,
        )
        assert res1["sent"] == 1
        assert res1["requeued"] == 1
        assert res1["failed"] == 1
        assert tg_client.sent_photos[0]["uploaded_bytes"] is True
        kb = tg_client.sent_photos[0]["reply_markup"]["inline_keyboard"]
        assert len(kb) == 1
        assert [btn["text"] for btn in kb[0]] == ["👤 ثبت‌نام خودم", "👥 خودم و همراهانم"]

        # Second pass after retry_after elapsed: chat 1002 uses cached file_id (no byte upload!)
        res2 = dispatch_bot_campaign_messages(
            factory,
            settings=enabled_settings,
            clients={"telegram": tg_client, "bale": bale_client},
            sleep_fn=lambda _: None,
            now_fn=lambda: now + timedelta(seconds=5),
        )
        assert res2["sent"] == 1
        assert len(tg_client.sent_photos) == 2
        assert tg_client.sent_photos[1]["uploaded_bytes"] is False
        assert tg_client.sent_photos[1]["photo_file_id"].startswith("telegram_fid_")

        # Dispatch SMS + reconcile
        sms_client = SpyKavenegarClient()
        sms_res = dispatch_sms_campaign_messages(
            factory, settings=enabled_settings, client=sms_client
        )
        assert sms_res["sent"] == 1
        assert sms_client.sent[0]["local_id"] >= 1_000_000_000
        rec_res = reconcile_campaign_sms_statuses(factory, client=sms_client)
        assert rec_res["delivered"] == 1

        # Manual retry on failed Bale delivery preserves attempt 1 and succeeds on attempt 2
        with factory() as session:
            bale_del = session.scalar(
                select(CampaignDelivery).where(
                    CampaignDelivery.campaign_id == camp_id,
                    CampaignDelivery.channel == "bale",
                )
            )
            assert bale_del.status == "failed"
            assert bale_del.failure_kind == "retryable"
            bale_del_id = bale_del.id

        retry_resp = admin_client.post(
            f"/api/admin/campaigns/{camp_id}/retry",
            headers=write_headers(admin_client),
            json={"delivery_ids": [bale_del_id]},
        )
        assert retry_resp.status_code == 200
        assert retry_resp.json()["retried_count"] == 1

        res3 = dispatch_bot_campaign_messages(
            factory,
            settings=enabled_settings,
            clients={"telegram": tg_client, "bale": bale_client},
            sleep_fn=lambda _: None,
        )
        assert res3["sent"] == 1
        with factory() as session:
            attempts = session.scalars(
                select(CampaignAttempt)
                .where(CampaignAttempt.delivery_id == bale_del_id)
                .order_by(CampaignAttempt.attempt_number)
            ).all()
            assert len(attempts) == 2
            assert attempts[0].outcome == "failed"
            assert attempts[1].outcome == "sent"
            assert attempts[1].trigger == "manual_retry"

        # Conversion 1: g_tg clicks bot invite button cp:s:{camp_id}:{ev_target}
        cb_update = {
            "update_id": 9901,
            "callback_query": {
                "id": "cb-1",
                "from": {"id": 1001},
                "data": f"cp:s:{camp_id}:{ids['ev_target']}",
                "message": {"message_id": 501, "chat": {"id": 1001, "type": "private"}},
            },
        }
        assert process_update(
            factory, platform="telegram", raw_update=cb_update, client=tg_client
        ) == (UpdateResult.PROCESSED)

        # Conversion 2: g_sms registers on web with campaign_id + 1 companion
        with TestClient(app, base_url=ORIGIN) as guest_client:
            g_login = guest_client.post(
                "/api/auth/guest/login",
                headers={"Origin": ORIGIN, "Sec-Fetch-Site": "same-origin"},
                json={"phone": "09120001003", "password": "guest-password-123"},
            )
            assert g_login.status_code == 200
            web_reg = guest_client.post(
                f"/api/public/events/{ids['ev_target']}/register",
                headers=write_headers(guest_client),
                json={
                    "request_id": str(uuid4()),
                    "campaign_id": camp_id,
                    "companions": [
                        {"first_name": "همراه", "last_name": "تستی", "phone": "09120009999"}
                    ],
                },
            )
            assert web_reg.status_code == 200

        # Conversion 3: g_bale registers independently (no campaign_id) after confirmed_at
        with factory() as session, session.begin():
            session.add(
                Registration(
                    event_id=ids["ev_target"],
                    guest_id=ids["g_bale"],
                    status="active",
                    attendance="pending",
                    source="public",
                )
            )

        # Verify campaign report counts!
        detail = admin_client.get(f"/api/admin/campaigns/{camp_id}").json()
        conv = detail["conversion"]
        assert conv["invited_guests"] == 3
        assert conv["bot_clicks"]["telegram"] == 1
        assert conv["direct_registrations"] == {"total": 2, "telegram": 1, "bale": 0, "sms": 1}
        assert conv["indirect_registrations"] == 1
        assert conv["companion_registrations"] == 1
        assert conv["total_invited_registered"] == 3
        assert conv["total_seats"] == 4
        # Pre-existing registration (g_reg) is NOT counted!
        assert detail["stats"]["delivered"] == 1
        assert detail["stats"]["sent"] == 3
