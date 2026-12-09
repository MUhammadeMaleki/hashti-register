import asyncio
from datetime import UTC, datetime, timedelta
from io import BytesIO

from fastapi import Request
from PIL import Image
from sqlalchemy import delete, func, select
from starlette.datastructures import Headers, UploadFile
from test_management import management_environment  # noqa: F401

from app.bot.cli import run_cleanup, run_dispatch_once
from app.bot.clients.base import BotDeliveryError
from app.bot.dispatcher import (
    RETRY_BACKOFF_MINUTES,
    cleanup_expired_bot_data,
    dispatch_pending_outbox,
)
from app.core.database import build_session_factory
from app.models import (
    BotConversation,
    BotLink,
    BotOutbox,
    BotProcessedUpdate,
    Event,
    EventSecretary,
    Guest,
    GuestAccount,
    PaymentSubmission,
    Registration,
    User,
    Wallet,
)
from app.services import payments as payments_api
from app.services.actor import bot_guest_context
from app.services.auth import Actor
from app.services.payment_review import review_payment


class SpyBotClient:
    def __init__(self):
        self.messages: list[dict] = []
        self.photos: list[dict] = []
        self.clears: list[tuple[int, int]] = []
        self.next_message_id = 5000
        self.on_send_message = None
        self.on_clear = None

    def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        reply_markup: dict | None = None,
        parse_mode: str | None = None,
    ) -> int:
        _ = parse_mode
        if self.on_send_message is not None:
            self.on_send_message(chat_id, text, reply_markup)
        self.next_message_id += 1
        self.messages.append(
            {
                "chat_id": chat_id,
                "text": text,
                "reply_markup": reply_markup,
                "message_id": self.next_message_id,
            }
        )
        return self.next_message_id

    def send_photo(
        self,
        chat_id: int,
        photo: bytes,
        *,
        filename: str = "receipt.jpg",
        caption: str | None = None,
        reply_markup: dict | None = None,
    ) -> int:
        self.next_message_id += 1
        self.photos.append(
            {
                "chat_id": chat_id,
                "size": len(photo),
                "filename": filename,
                "caption": caption,
                "reply_markup": reply_markup,
                "message_id": self.next_message_id,
            }
        )
        return self.next_message_id

    def clear_reply_markup(self, chat_id: int, message_id: int) -> None:
        if self.on_clear is not None:
            self.on_clear(chat_id, message_id)
        self.clears.append((chat_id, message_id))


def empty_request() -> Request:
    return Request({"type": "http", "method": "POST", "path": "/", "headers": []})


def png_upload() -> UploadFile:
    buf = BytesIO()
    Image.new("RGB", (8, 8), "green").save(buf, format="PNG")
    buf.seek(0)
    return UploadFile(
        file=buf,
        filename="receipt.png",
        headers=Headers({"content-type": "image/png"}),
    )


def test_payment_submitted_outbox_dedup_photo_dispatch_and_review_clear(
    management_environment, monkeypatch, tmp_path  # noqa: F811
):
    engine, _ = management_environment
    monkeypatch.setattr(payments_api, "RECEIPT_DIR", tmp_path / "receipts")
    factory = build_session_factory(engine)

    with factory() as session, session.begin():
        boss = User(
            username="disp-boss", full_name="مدیر کل", password_hash="hash", role="super_admin"
        )
        sec = User(
            username="disp-sec", full_name="دبیر", password_hash="hash", role="secretary"
        )
        guest = Guest(first_name="مهمان", last_name="رسید", phone="09120001111")
        event = Event(event_number=1101, title="هشتی دیسپچر", registration_status="open")
        session.add_all([boss, sec, guest, event])
        session.flush()
        session.add(Wallet(guest_id=guest.id, balance=0))
        session.add(Registration(event_id=event.id, guest_id=guest.id, source="telegram"))
        # Boss is also assigned as secretary -> must still receive only ONE outbox row per link.
        session.add_all(
            [
                EventSecretary(event_id=event.id, user_id=boss.id),
                EventSecretary(event_id=event.id, user_id=sec.id),
            ]
        )
        boss_tg = BotLink(
            platform="telegram",
            platform_user_id=11101,
            platform_chat_id=21101,
            actor_type="user",
            user_id=boss.id,
            linked_via="web_token",
        )
        sec_bale = BotLink(
            platform="bale",
            platform_user_id=11102,
            platform_chat_id=21102,
            actor_type="user",
            user_id=sec.id,
            linked_via="web_token",
        )
        guest_tg = BotLink(
            platform="telegram",
            platform_user_id=11103,
            platform_chat_id=21103,
            actor_type="guest",
            guest_id=guest.id,
            linked_via="share_contact",
        )
        session.add_all([boss_tg, sec_bale, guest_tg])
        session.flush()
        boss_id, event_id, guest_link_id = boss.id, event.id, guest_tg.id

    with factory() as session:
        actor = bot_guest_context(session.get(BotLink, guest_link_id))
        # Independent receipt notifies the super-admin, not event secretaries.
        asyncio.run(
            payments_api.submit(
                empty_request(),
                session,
                actor,
                event_id=None,
                amount=100,
                tracking_code="IND-1",
                receipt=None,
                key="ind-submit",
                source="telegram",
            )
        )
        assert session.scalar(select(func.count()).select_from(BotOutbox)) == 1
        session.rollback()

        # Event receipt with image enqueues 2 staff rows (boss Telegram + sec Bale), idempotent.
        created = asyncio.run(
            payments_api.submit(
                empty_request(),
                session,
                actor,
                event_id=event_id,
                amount=250000,
                tracking_code="TRK-1101",
                receipt=png_upload(),
                key="evt-submit",
                source="telegram",
            )
        )
        replay = asyncio.run(
            payments_api.submit(
                empty_request(),
                session,
                actor,
                event_id=event_id,
                amount=250000,
                tracking_code="TRK-1101",
                receipt=png_upload(),
                key="evt-submit",
                source="telegram",
            )
        )
        assert replay == created
        payment_id = created["id"]

    tg_client, bale_client = SpyBotClient(), SpyBotClient()
    summary = dispatch_pending_outbox(factory, clients={"telegram": tg_client, "bale": bale_client})
    assert (summary.claimed, summary.sent, summary.skipped, summary.dead) == (3, 3, 0, 0)
    assert len(tg_client.photos) == 1 and len(bale_client.photos) == 1
    assert tg_client.photos[0]["chat_id"] == 21101
    assert "۲۵۰٬۰۰۰ تومان" in tg_client.photos[0]["caption"]
    assert tg_client.photos[0]["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == (
        f"pr:ok:{payment_id}"
    )

    # Approve receipt -> queues payment_buttons_clear (2) + payment_reviewed (1 guest).
    with factory() as session:
        review_payment(
            session,
            payment_id=payment_id,
            approve=True,
            reason=None,
            actor=Actor(type="user", id=boss_id, session_id=1, role="super_admin"),
            key="approve-1101",
        )

    summary2 = dispatch_pending_outbox(
        factory, clients={"telegram": tg_client, "bale": bale_client}
    )
    assert (summary2.claimed, summary2.sent, summary2.skipped) == (3, 3, 0)
    assert tg_client.clears == [(21101, tg_client.photos[0]["message_id"])]
    assert bale_client.clears == [(21102, bale_client.photos[0]["message_id"])]
    assert len(tg_client.messages) == 2
    assert tg_client.messages[-1]["chat_id"] == 21103
    assert "تأیید شد" in tg_client.messages[-1]["text"]
    assert "۲۵۰٬۰۰۰ تومان" in tg_client.messages[-1]["text"]


def test_live_recipient_revalidation_skips_unlinked_deactivated_unassigned_and_reviewed(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    now = datetime.now(UTC)

    with factory() as session, session.begin():
        u_revoked = User(
            username="u-rev", full_name="قطع", password_hash="hash", role="super_admin"
        )
        u_inactive = User(
            username="u-inact",
            full_name="غیرفعال",
            password_hash="hash",
            role="super_admin",
            is_active=False,
        )
        u_unassigned = User(
            username="u-unass", full_name="غیرمنتسب", password_hash="hash", role="secretary"
        )
        u_active = User(
            username="u-act", full_name="فعال", password_hash="hash", role="super_admin"
        )
        g_revoked = Guest(first_name="مهمان", last_name="قطع", phone="09120001121")
        g_disabled = Guest(first_name="مهمان", last_name="مسدود", phone="09120001122")
        event = Event(event_number=1102, title="هشتی کنترل گیرنده")
        session.add_all(
            [u_revoked, u_inactive, u_unassigned, u_active, g_revoked, g_disabled, event]
        )
        session.flush()
        session.add_all(
            [
                Wallet(guest_id=g_revoked.id, balance=0),
                Wallet(guest_id=g_disabled.id, balance=0),
                GuestAccount(
                    guest_id=g_disabled.id,
                    phone=g_disabled.phone,
                    password_hash="hash",
                    is_active=False,
                ),
            ]
        )
        approved_payment = PaymentSubmission(
            guest_id=g_revoked.id,
            event_id=event.id,
            amount=100,
            tracking_code="DONE",
            status="approved",
            reviewed_by=u_active.id,
            reviewed_at=now,
            idempotency_key="already-done",
            source="web",
        )
        l_revoked = BotLink(
            platform="telegram",
            platform_user_id=11201,
            platform_chat_id=21201,
            actor_type="user",
            user_id=u_revoked.id,
            linked_via="web_token",
            revoked_at=now,
            revoked_reason="user_unlinked",
        )
        l_inactive = BotLink(
            platform="telegram",
            platform_user_id=11202,
            platform_chat_id=21202,
            actor_type="user",
            user_id=u_inactive.id,
            linked_via="web_token",
        )
        l_unassigned = BotLink(
            platform="telegram",
            platform_user_id=11203,
            platform_chat_id=21203,
            actor_type="user",
            user_id=u_unassigned.id,
            linked_via="web_token",
        )
        l_active = BotLink(
            platform="telegram",
            platform_user_id=11204,
            platform_chat_id=21204,
            actor_type="user",
            user_id=u_active.id,
            linked_via="web_token",
        )
        l_g_revoked = BotLink(
            platform="telegram",
            platform_user_id=11205,
            platform_chat_id=21205,
            actor_type="guest",
            guest_id=g_revoked.id,
            linked_via="share_contact",
            revoked_at=now,
            revoked_reason="user_unlinked",
        )
        l_g_disabled = BotLink(
            platform="telegram",
            platform_user_id=11206,
            platform_chat_id=21206,
            actor_type="guest",
            guest_id=g_disabled.id,
            linked_via="share_contact",
        )
        session.add_all(
            [
                approved_payment,
                l_revoked,
                l_inactive,
                l_unassigned,
                l_active,
                l_g_revoked,
                l_g_disabled,
            ]
        )
        session.flush()
        # Assign then remove u_unassigned to mirror unassignment after enqueue.
        session.add(EventSecretary(event_id=event.id, user_id=u_unassigned.id))
        session.flush()
        session.execute(
            delete(EventSecretary).where(
                EventSecretary.event_id == event.id, EventSecretary.user_id == u_unassigned.id
            )
        )
        reg_payload = {
            "event_number": 1102,
            "event_title": "هشتی کنترل گیرنده",
            "source": "public",
            "successful_count": 1,
            "active_count": 1,
            "members": [
                {
                    "first_name": "تست",
                    "last_name": "گیرنده",
                    "phone": "09120001121",
                    "is_new_guest": True,
                }
            ],
        }
        session.add_all(
            [
                BotOutbox(
                    dedup_key="skip-revoked-staff",
                    platform="telegram",
                    bot_link_id=l_revoked.id,
                    chat_id=l_revoked.platform_chat_id,
                    event_type="registration_created",
                    ref_entity_type="event",
                    ref_entity_id=event.id,
                    payload_json=reg_payload,
                ),
                BotOutbox(
                    dedup_key="skip-inactive-staff",
                    platform="telegram",
                    bot_link_id=l_inactive.id,
                    chat_id=l_inactive.platform_chat_id,
                    event_type="registration_created",
                    ref_entity_type="event",
                    ref_entity_id=event.id,
                    payload_json=reg_payload,
                ),
                BotOutbox(
                    dedup_key="skip-unassigned-sec",
                    platform="telegram",
                    bot_link_id=l_unassigned.id,
                    chat_id=l_unassigned.platform_chat_id,
                    event_type="registration_created",
                    ref_entity_type="event",
                    ref_entity_id=event.id,
                    payload_json=reg_payload,
                ),
                BotOutbox(
                    dedup_key="skip-already-reviewed-payment",
                    platform="telegram",
                    bot_link_id=l_active.id,
                    chat_id=l_active.platform_chat_id,
                    event_type="payment_submitted",
                    ref_entity_type="payment_submission",
                    ref_entity_id=approved_payment.id,
                    payload_json={"payment_id": approved_payment.id, "event_id": event.id},
                ),
                BotOutbox(
                    dedup_key="skip-unlinked-guest",
                    platform="telegram",
                    bot_link_id=l_g_revoked.id,
                    chat_id=l_g_revoked.platform_chat_id,
                    event_type="payment_reviewed",
                    ref_entity_type="payment_submission",
                    ref_entity_id=approved_payment.id,
                    payload_json={"payment_id": approved_payment.id, "status": "approved"},
                ),
                BotOutbox(
                    dedup_key="skip-disabled-guest",
                    platform="telegram",
                    bot_link_id=l_g_disabled.id,
                    chat_id=l_g_disabled.platform_chat_id,
                    event_type="payment_reviewed",
                    ref_entity_type="payment_submission",
                    ref_entity_id=approved_payment.id,
                    payload_json={"payment_id": approved_payment.id, "status": "approved"},
                ),
            ]
        )

    spy = SpyBotClient()
    summary = dispatch_pending_outbox(factory, clients={"telegram": spy})
    assert (summary.claimed, summary.sent, summary.skipped, summary.dead) == (6, 0, 6, 0)
    assert spy.messages == [] and spy.photos == [] and spy.clears == []
    with factory() as session:
        statuses = set(session.scalars(select(BotOutbox.status)).all())
        assert statuses == {"skipped"}


def test_transient_retry_backoff_permanent_dead_and_stuck_recovery(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    base_time = datetime(2026, 11, 30, 12, 0, 0, tzinfo=UTC)

    with factory() as session, session.begin():
        boss = User(
            username="retry-boss", full_name="مدیر", password_hash="hash", role="super_admin"
        )
        event = Event(event_number=1103, title="هشتی تلاش مجدد")
        session.add_all([boss, event])
        session.flush()
        link = BotLink(
            platform="telegram",
            platform_user_id=11301,
            platform_chat_id=21301,
            actor_type="user",
            user_id=boss.id,
            linked_via="web_token",
        )
        session.add(link)
        session.flush()
        payload = {
            "event_number": 1103,
            "event_title": "هشتی تلاش مجدد",
            "source": "telegram",
            "successful_count": 1,
            "active_count": 1,
            "members": [
                {
                    "first_name": "تست",
                    "last_name": "بک‌آف",
                    "phone": "09120001131",
                    "is_new_guest": True,
                }
            ],
        }
        transient_row = BotOutbox(
            dedup_key="transient-backoff-test",
            platform="telegram",
            bot_link_id=link.id,
            chat_id=link.platform_chat_id,
            event_type="registration_created",
            ref_entity_type="event",
            ref_entity_id=event.id,
            payload_json=payload,
            next_retry_at=base_time,
        )
        permanent_row = BotOutbox(
            dedup_key="permanent-403-test",
            platform="bale",
            bot_link_id=link.id,
            chat_id=link.platform_chat_id,
            event_type="registration_created",
            ref_entity_type="event",
            ref_entity_id=event.id,
            payload_json=payload,
            next_retry_at=base_time,
        )
        best_effort_clear = BotOutbox(
            dedup_key="best-effort-clear-unsupported",
            platform="bale",
            bot_link_id=link.id,
            chat_id=link.platform_chat_id,
            event_type="payment_buttons_clear",
            ref_entity_type="payment_submission",
            ref_entity_id=999,
            payload_json={"payment_id": 999, "message_id": 1234, "status": "approved"},
            next_retry_at=base_time,
        )
        stuck_row = BotOutbox(
            dedup_key="stuck-processing-row",
            platform="telegram",
            bot_link_id=link.id,
            chat_id=link.platform_chat_id,
            event_type="registration_created",
            ref_entity_type="event",
            ref_entity_id=event.id,
            payload_json=payload,
            status="processing",
            updated_at=base_time - timedelta(minutes=3),
            next_retry_at=base_time - timedelta(minutes=3),
        )
        fresh_processing = BotOutbox(
            dedup_key="fresh-processing-row",
            platform="telegram",
            bot_link_id=link.id,
            chat_id=link.platform_chat_id,
            event_type="registration_created",
            ref_entity_type="event",
            ref_entity_id=event.id,
            payload_json=payload,
            status="processing",
            updated_at=base_time - timedelta(seconds=30),
            next_retry_at=base_time - timedelta(seconds=30),
        )
        session.add_all(
            [transient_row, permanent_row, best_effort_clear, stuck_row, fresh_processing]
        )
        session.flush()
        transient_id = transient_row.id
        permanent_id = permanent_row.id
        clear_id = best_effort_clear.id
        stuck_id = stuck_row.id
        fresh_id = fresh_processing.id

    # Permanent 403 -> immediate dead; permanent error on payment_buttons_clear -> skipped.
    failing_bale = SpyBotClient()

    def raise_perm(*args, **kwargs):
        raise BotDeliveryError("403 Forbidden: bot was blocked", permanent=True, status_code=403)

    failing_bale.on_send_message = raise_perm
    failing_bale.on_clear = lambda *a: (_ for _ in ()).throw(
        BotDeliveryError("400 edit not supported", permanent=True, status_code=400)
    )
    bale_summary = dispatch_pending_outbox(
        factory, clients={"bale": failing_bale}, now_fn=lambda: base_time
    )
    assert (bale_summary.dead, bale_summary.skipped) == (1, 1)
    with factory() as session:
        perm = session.get(BotOutbox, permanent_id)
        assert perm.status == "dead" and perm.attempt_count == 1
        cleared = session.get(BotOutbox, clear_id)
        assert cleared.status == "skipped" and cleared.attempt_count == 1

    # Transient errors follow exact 1, 3, 10, 30 minute backoff and move to dead on 5th failure.
    failing_tg = SpyBotClient()
    failing_tg.on_send_message = lambda *a: (_ for _ in ()).throw(
        BotDeliveryError("502 Bad Gateway", permanent=False, status_code=502)
    )
    current = base_time
    for idx, expected_minutes in enumerate(RETRY_BACKOFF_MINUTES, start=1):
        res = dispatch_pending_outbox(
            factory, clients={"telegram": failing_tg}, now_fn=lambda c=current: c
        )
        assert res.retried == 1 and res.dead == 0
        with factory() as session:
            row = session.get(BotOutbox, transient_id)
            assert row.status == "pending"
            assert row.attempt_count == idx
            assert row.next_retry_at == current + timedelta(minutes=expected_minutes)
        # Before next_retry_at, it is NOT claimed.
        just_before = current + timedelta(minutes=expected_minutes) - timedelta(seconds=1)
        early = dispatch_pending_outbox(
            factory,
            clients={"telegram": failing_tg},
            now_fn=lambda t=just_before: t,
        )
        assert early.claimed == 0
        current = current + timedelta(minutes=expected_minutes)

    # 5th failure moves the row to dead.
    fifth = dispatch_pending_outbox(
        factory, clients={"telegram": failing_tg}, now_fn=lambda: current
    )
    assert fifth.dead == 1 and fifth.retried == 0
    with factory() as session:
        row = session.get(BotOutbox, transient_id)
        assert row.status == "dead" and row.attempt_count == 5

    # Recover stuck processing (>2 min) and deliver it, while keeping fresh processing untouched.
    healthy_tg = SpyBotClient()
    recovered_summary = dispatch_pending_outbox(
        factory,
        clients={"telegram": healthy_tg},
        recover_stuck=True,
        now_fn=lambda: base_time,
    )
    assert recovered_summary.recovered == 1
    assert recovered_summary.sent == 1
    with factory() as session:
        assert session.get(BotOutbox, stuck_id).status == "sent"
        assert session.get(BotOutbox, fresh_id).status == "processing"


def test_millisecond_review_race_window_triggers_immediate_best_effort_clear(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        boss = User(
            username="race-boss", full_name="مدیر", password_hash="hash", role="super_admin"
        )
        guest = Guest(first_name="مسابقه", last_name="پنجره", phone="09120001141")
        event = Event(event_number=1104, title="پنجره میلی‌ثانیه‌ای")
        session.add_all([boss, guest, event])
        session.flush()
        session.add(Wallet(guest_id=guest.id, balance=0))
        boss_link = BotLink(
            platform="telegram",
            platform_user_id=11401,
            platform_chat_id=21401,
            actor_type="user",
            user_id=boss.id,
            linked_via="web_token",
        )
        payment = PaymentSubmission(
            guest_id=guest.id,
            event_id=event.id,
            amount=180000,
            tracking_code="RACE-WIN",
            idempotency_key="race-window-payment",
            source="web",
        )
        session.add_all([boss_link, payment])
        session.flush()
        outbox = BotOutbox(
            dedup_key=f"pay_sub:{payment.id}:{boss_link.id}",
            platform="telegram",
            bot_link_id=boss_link.id,
            chat_id=boss_link.platform_chat_id,
            event_type="payment_submitted",
            ref_entity_type="payment_submission",
            ref_entity_id=payment.id,
            payload_json={
                "payment_id": payment.id,
                "event_id": event.id,
                "event_number": 1104,
                "event_title": "پنجره میلی‌ثانیه‌ای",
                "guest_name": "مسابقه پنجره",
                "guest_phone": "09120001141",
                "amount": 180000,
                "tracking_code": "RACE-WIN",
                "has_image": False,
            },
        )
        session.add(outbox)
        session.flush()
        boss_id, payment_id, outbox_id = boss.id, payment.id, outbox.id

    spy = SpyBotClient()

    def review_during_http(*args, **kwargs):
        # Payment gets approved in another session while the HTTP call is in flight!
        with factory() as other_session:
            review_payment(
                other_session,
                payment_id=payment_id,
                approve=True,
                reason=None,
                actor=Actor(type="user", id=boss_id, session_id=1, role="super_admin"),
                key="in-flight-approve",
            )

    spy.on_send_message = review_during_http
    summary = dispatch_pending_outbox(factory, clients={"telegram": spy})
    assert summary.sent == 1
    sent_msg_id = spy.messages[0]["message_id"]
    assert spy.clears == [(21401, sent_msg_id)]
    with factory() as session:
        parent = session.get(BotOutbox, outbox_id)
        assert parent.status == "sent" and parent.sent_message_id == sent_msg_id
        clear_row = session.scalar(
            select(BotOutbox).where(BotOutbox.event_type == "payment_buttons_clear")
        )
        assert clear_row is not None
        assert clear_row.parent_outbox_id == outbox_id
        assert clear_row.status == "sent"
        assert clear_row.payload_json["message_id"] == sent_msg_id


def test_cleanup_preserves_telegram_offset_active_rate_limit_and_dead_outbox_plus_cli(
    management_environment,  # noqa: F811
):
    engine, settings = management_environment
    factory = build_session_factory(engine)
    now = datetime.now(UTC)

    with factory() as session, session.begin():
        boss = User(
            username="clean-boss", full_name="مدیر", password_hash="hash", role="super_admin"
        )
        session.add(boss)
        session.flush()
        link = BotLink(
            platform="telegram",
            platform_user_id=11501,
            platform_chat_id=21501,
            actor_type="user",
            user_id=boss.id,
            linked_via="web_token",
        )
        session.add(link)
        session.flush()

        # Processed updates: old Telegram (400, 500), old Bale (100), recent Telegram (501).
        session.add_all(
            [
                BotProcessedUpdate(
                    platform="telegram",
                    update_id=400,
                    status="processed",
                    received_at=now - timedelta(days=10),
                    updated_at=now - timedelta(days=10),
                ),
                BotProcessedUpdate(
                    platform="telegram",
                    update_id=500,
                    status="processed",
                    received_at=now - timedelta(days=10),
                    updated_at=now - timedelta(days=10),
                ),
                BotProcessedUpdate(
                    platform="bale",
                    update_id=100,
                    status="processed",
                    received_at=now - timedelta(days=10),
                    updated_at=now - timedelta(days=10),
                ),
                BotProcessedUpdate(
                    platform="telegram",
                    update_id=501,
                    status="processing",
                    received_at=now - timedelta(days=1),
                    updated_at=now - timedelta(days=1),
                ),
            ]
        )

        # Conversations: old without rate-limit (delete), old WITH active 15m window (keep), fresh.
        session.add_all(
            [
                BotConversation(
                    platform="bale",
                    chat_id=1,
                    expires_at=now - timedelta(hours=30),
                ),
                BotConversation(
                    platform="bale",
                    chat_id=2,
                    expires_at=now - timedelta(hours=30),
                    link_code_failed_attempts=5,
                    link_code_window_started_at=now - timedelta(minutes=5),
                ),
                BotConversation(
                    platform="telegram",
                    chat_id=3,
                    expires_at=now + timedelta(minutes=20),
                ),
            ]
        )

        # Outbox: old sent parent + old sent child (both deleted cleanly), old dead (keep), recent.
        old_parent = BotOutbox(
            dedup_key="old-sent-parent",
            platform="telegram",
            bot_link_id=link.id,
            chat_id=link.platform_chat_id,
            event_type="payment_submitted",
            ref_entity_type="payment_submission",
            ref_entity_id=1,
            payload_json={},
            status="sent",
            updated_at=now - timedelta(days=40),
        )
        old_dead = BotOutbox(
            dedup_key="old-dead-row",
            platform="telegram",
            bot_link_id=link.id,
            chat_id=link.platform_chat_id,
            event_type="registration_created",
            ref_entity_type="event",
            ref_entity_id=1,
            payload_json={},
            status="dead",
            updated_at=now - timedelta(days=40),
        )
        recent_sent = BotOutbox(
            dedup_key="recent-sent-row",
            platform="telegram",
            bot_link_id=link.id,
            chat_id=link.platform_chat_id,
            event_type="registration_created",
            ref_entity_type="event",
            ref_entity_id=1,
            payload_json={},
            status="sent",
            updated_at=now - timedelta(days=5),
        )
        session.add_all([old_parent, old_dead, recent_sent])
        session.flush()
        old_child = BotOutbox(
            dedup_key="old-sent-child",
            platform="telegram",
            bot_link_id=link.id,
            chat_id=link.platform_chat_id,
            event_type="payment_buttons_clear",
            ref_entity_type="payment_submission",
            ref_entity_id=1,
            parent_outbox_id=old_parent.id,
            payload_json={},
            status="sent",
            updated_at=now - timedelta(days=40),
        )
        session.add(old_child)

    counts = cleanup_expired_bot_data(factory, now_fn=lambda: now)
    assert counts == {"processed_updates": 2, "conversations": 1, "outbox": 2}
    with factory() as session:
        remaining_updates = session.scalars(
            select(BotProcessedUpdate.update_id).order_by(BotProcessedUpdate.update_id)
        ).all()
        assert remaining_updates == [500, 501]
        remaining_chats = session.scalars(
            select(BotConversation.chat_id).order_by(BotConversation.chat_id)
        ).all()
        assert remaining_chats == [2, 3]
        remaining_keys = set(session.scalars(select(BotOutbox.dedup_key)).all())
        assert remaining_keys == {"old-dead-row", "recent-sent-row"}

    # CLI helpers execute cleanly against real PostgreSQL settings.
    assert run_dispatch_once(settings, limit=10)["recovered"] == 0
    assert run_cleanup(settings) == {"processed_updates": 0, "conversations": 0, "outbox": 0}
