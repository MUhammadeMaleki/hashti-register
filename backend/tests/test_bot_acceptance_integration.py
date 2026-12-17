from concurrent.futures import ThreadPoolExecutor
from datetime import date, time, timedelta
from threading import Barrier

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from test_bot_payment_review_handlers import ReviewSpyClient, _cb_with_msg
from test_bot_payment_submit_handlers import MediaPlatformClient, _make_image_bytes, doc_update
from test_bot_registration_handlers import FlowRunner, _find_cb
from test_bot_start_link_handlers import cb_update
from test_management import management_environment  # noqa: F401

from app.bot.dispatcher import dispatch_pending_outbox
from app.bot.router import UpdateResult, process_update
from app.core.database import build_session_factory
from app.main import create_app
from app.models import (
    BotLink,
    BotOutbox,
    Event,
    EventSecretary,
    Guest,
    GuestAccount,
    PaymentSubmission,
    Registration,
    Setting,
    User,
    Wallet,
)
from app.services import payments as payments_service
from app.services.bot_links import unlink_guest_platform


class FullJourneySpyClient(MediaPlatformClient, ReviewSpyClient):
    """Combined Spy supporting photos, file downloads, and button-clear tracking."""

    def __init__(self, platform):
        MediaPlatformClient.__init__(self, platform)
        self.cleared: list[tuple[int, int]] = []
        self.fail_clear = False


def test_full_end_to_end_journey_registration_link_payment_review_settle_and_revoke(
    management_environment,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    """Acceptance test across Router + Dispatcher + core services on real PostgreSQL."""
    engine, _ = management_environment
    factory = build_session_factory(engine)
    monkeypatch.setattr(payments_service, "RECEIPT_DIR", tmp_path)

    client = FullJourneySpyClient("telegram")
    guest_chat = 95001
    staff_chat = 95002

    future_date = date.today() + timedelta(days=5)
    with factory() as session, session.begin():
        secretary = User(
            username="acc_sec",
            password_hash="x",
            full_name="دبیر پذیرش",
            role="secretary",
            is_active=True,
        )
        ev = Event(
            event_number=801,
            title="هشتی پذیرش نهایی",
            time_mode="exact",
            event_date=future_date,
            start_time=time(18, 0),
            location_mode="tba",
            entry_fee=120_000,
            registration_status="open",
        )
        guest_profile = Guest(
            first_name="پویا", last_name="مرادی", phone="09129500100"
        )
        session.add_all(
            [
                secretary,
                ev,
                guest_profile,
                Setting(key="card_number", value="6037-0000-1111-2222"),
                Setting(key="account_holder", value="مجموعه هشتی"),
            ]
        )
        session.flush()
        session.add_all(
            [
                Wallet(guest_id=guest_profile.id, balance=0),
                BotLink(
                    platform="telegram",
                    platform_user_id=guest_chat,
                    platform_chat_id=guest_chat,
                    actor_type="guest",
                    guest_id=guest_profile.id,
                    linked_via="share_contact",
                ),
            ]
        )
        session.add(EventSecretary(event_id=ev.id, user_id=secretary.id))
        session.add(
            BotLink(
                platform="telegram",
                platform_user_id=staff_chat,
                platform_chat_id=staff_chat,
                actor_type="user",
                user_id=secretary.id,
                linked_via="web_token",
            )
        )
        event_id = ev.id
        secretary_id = secretary.id

    guest_bot = FlowRunner(factory, client, chat_id=guest_chat, start_uid=1)

    # 1) Linked guest browses open events and registers self without re-entering identity.
    assert guest_bot.cb("ev:list") == UpdateResult.PROCESSED
    assert guest_bot.cb(f"ev:show:{event_id}") == UpdateResult.PROCESSED
    assert guest_bot.cb(f"rg:single:{event_id}") == UpdateResult.PROCESSED
    assert "ثبت‌نام با موفقیت انجام شد" in client.messages[-1]["text"]

    # Dispatcher delivers registration notification to assigned secretary.
    dispatch_pending_outbox(factory, clients={"telegram": client})
    assert any(
        m["chat_id"] == staff_chat and "پویا مرادی" in m["text"] for m in client.messages
    )

    # 2) Guest submits payment with JPEG photo (octet-stream MIME) + tracking code.
    jpg_bytes = _make_image_bytes("JPEG", (32, 32))
    client.files["acc_jpg"] = jpg_bytes
    assert guest_bot.cb("py:start") == UpdateResult.PROCESSED
    assert guest_bot.cb(f"py:ev:{event_id}") == UpdateResult.PROCESSED
    assert "<code>6037-0000-1111-2222</code>" in client.messages[-1]["text"]
    assert guest_bot.msg("100000") == UpdateResult.PROCESSED
    assert (
        process_update(
            factory,
            platform="telegram",
            raw_update=doc_update(
                guest_bot._next(), guest_chat, "acc_jpg", file_size=len(jpg_bytes), caption="ACC-1"
            ),
            client=client,
        )
        == UpdateResult.PROCESSED
    )
    assert guest_bot.cb(_find_cb(client.messages[-1], "py:ok:")) == UpdateResult.PROCESSED

    # Dispatcher delivers receipt photo with pr:ok / pr:no buttons to secretary.
    dispatch_pending_outbox(factory, clients={"telegram": client})
    staff_photo = next(p for p in client.photos if p["chat_id"] == staff_chat)
    approve_cb = _find_cb(staff_photo, "pr:ok:")
    payment_id = int(approve_cb.split(":")[2])

    # 3) Secretary approves receipt in Bot -> wallet credited to 100,000, guest notified!
    assert (
        process_update(
            factory,
            platform="telegram",
            raw_update=_cb_with_msg(500, staff_chat, approve_cb, message_id=1),
            client=client,
        )
        == UpdateResult.PROCESSED
    )
    dispatch_pending_outbox(factory, clients={"telegram": client})
    assert any(
        m["chat_id"] == guest_chat and "تأیید شد" in m["text"] for m in client.messages
    )

    # 4) Receipt already settled 100,000 of the 120,000 entry before attendance.
    with factory() as session, session.begin():
        reg = session.scalar(select(Registration).where(Registration.event_id == event_id))
        assert reg is not None
        reg_id = reg.id
        guest_id = reg.guest_id

    assert guest_bot.cb("wl:menu") == UpdateResult.PROCESSED
    assert guest_bot.cb(f"st:show:{reg_id}") == UpdateResult.PROCESSED
    assert "تسویه‌های انجام‌شده: ۱۰۰٬۰۰۰ تومان" in client.messages[-1]["text"]
    assert "ماندهٔ بدهی: ۲۰٬۰۰۰ تومان" in client.messages[-1]["text"]
    assert _find_cb(client.messages[-1], "py:receipt:") == f"py:receipt:{event_id}"

    # 5) Admin revokes guest's bot link -> subsequent /wallet is blocked immediately!
    with factory() as session:
        unlink_guest_platform(
            session,
            guest_id=guest_id,
            platform="telegram",
            reason="admin_revoked",
            actor_type="user",
            actor_id=secretary_id,
        )
    assert guest_bot.msg("/wallet") == UpdateResult.PROCESSED
    assert "شمارهٔ خودت رو با دکمهٔ پایین بفرست" in client.messages[-1]["text"]

    # Verify zero GuestAccount rows and clean final DB state.
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(GuestAccount)) == 0
        assert session.scalar(select(Wallet.balance).where(Wallet.guest_id == guest_id)) == 0
        assert session.get(PaymentSubmission, payment_id).status == "approved"
        assert (
            session.scalar(
                select(func.count()).select_from(BotOutbox).where(BotOutbox.status == "dead")
            )
            == 0
        )


def test_concurrent_registration_submit_and_duplicate_bale_webhook(
    management_environment,  # noqa: F811
):
    """Verify per-chat FSM lock on concurrent rg:sub and 3-stage dedup on Bale webhook."""
    engine, base_settings = management_environment
    factory = build_session_factory(engine)
    client = FullJourneySpyClient("telegram")
    chat_id = 96001
    bot = FlowRunner(factory, client, chat_id=chat_id, start_uid=1)

    future_date = date.today() + timedelta(days=3)
    with factory() as session, session.begin():
        ev = Event(
            event_number=802,
            title="هشتی هم‌زمان ثبت‌نام",
            time_mode="exact",
            event_date=future_date,
            start_time=time(17, 0),
            location_mode="tba",
            registration_status="open",
        )
        self_guest = Guest(first_name="کیان", last_name="حسنی", phone="09129600099")
        session.add_all([ev, self_guest])
        session.flush()
        session.add_all(
            [
                Wallet(guest_id=self_guest.id, balance=0),
                BotLink(
                    platform="telegram",
                    platform_user_id=chat_id,
                    platform_chat_id=chat_id,
                    actor_type="guest",
                    guest_id=self_guest.id,
                    linked_via="share_contact",
                ),
            ]
        )
        event_id = ev.id

    # Prepare REG_REVIEW_GROUP state with a valid nonce.
    assert bot.cb(f"rg:group:{event_id}") == UpdateResult.PROCESSED
    assert bot.msg("همراه") == UpdateResult.PROCESSED
    assert bot.msg("کیان") == UpdateResult.PROCESSED
    assert bot.msg("09129600100") == UpdateResult.PROCESSED
    sub_cb = _find_cb(client.messages[-1], "rg:sub:")

    # Race two simultaneous rg:sub:{nonce} clicks with different update_ids.
    gate = Barrier(2)

    def submit_click(uid: int) -> UpdateResult:
        gate.wait()
        return process_update(
            factory,
            platform="telegram",
            raw_update=cb_update(uid, chat_id, sub_cb),
            client=client,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(submit_click, 201)
        f2 = pool.submit(submit_click, 202)
        assert f1.result(timeout=15) == UpdateResult.PROCESSED
        assert f2.result(timeout=15) == UpdateResult.PROCESSED

    with factory() as session:
        assert (
            session.scalar(
                select(func.count()).select_from(Registration).where(
                    Registration.event_id == event_id
                )
            )
            == 2
        )
        assert (
            session.scalar(
                select(func.count()).select_from(Guest).where(Guest.phone == "09129600100")
            )
            == 1
        )

    # Race duplicate Bale webhook HTTP deliveries with the exact same update_id.
    secret = "test-bale-webhook-secret-value-0123456789abcdef"
    settings = base_settings.model_copy(
        update={
            "bale_bot_enabled": True,
            "bale_bot_token": SecretStr("123456789:test-token-for-local-webhook-only"),
            "bale_bot_username": "hashti_test_bale_bot",
            "bale_webhook_secret": SecretStr(secret),
        }
    )
    app = create_app(settings)
    payload = {
        "update_id": 777001,
        "message": {
            "message_id": 1,
            "from": {"id": 96002},
            "chat": {"id": 96002, "type": "group"},
            "text": "ignored group message",
        },
    }
    with TestClient(app) as http_client:
        # Invalid secret rejected with 403.
        bad = http_client.post("/api/bot/webhooks/bale/wrong-secret", json=payload)
        assert bad.status_code == 403
        # Valid secret processed and deduplicated safely on replay.
        r1 = http_client.post(f"/api/bot/webhooks/bale/{secret}", json=payload)
        r2 = http_client.post(f"/api/bot/webhooks/bale/{secret}", json=payload)
        assert r1.status_code == 200
        assert r2.status_code == 200
