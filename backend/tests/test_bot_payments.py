import asyncio
import hashlib

from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_management import ORIGIN, management_environment  # noqa: F401
from test_payments import guest
from test_payments import submit as web_submit

from app.core.database import build_session_factory
from app.main import create_app
from app.models import (
    AuditLog,
    BotLink,
    Event,
    Guest,
    GuestAccount,
    IdempotencyRequest,
    PaymentSubmission,
    Registration,
    Wallet,
)
from app.services.actor import bot_guest_context
from app.services.payments import list_mine, submit


def empty_request() -> Request:
    return Request({"type": "http", "method": "POST", "path": "/", "headers": []})


def test_bot_guest_submits_and_replays_payments_without_web_account(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        guest_profile = Guest(first_name="مهمان", last_name="ربات", phone="09120000401")
        session.add(guest_profile)
        session.flush()
        session.add(Wallet(guest_id=guest_profile.id))
        link = BotLink(
            platform="telegram",
            platform_user_id=7101,
            platform_chat_id=8101,
            actor_type="guest",
            guest_id=guest_profile.id,
            linked_via="share_contact",
        )
        event = Event(event_number=904, title="رویداد رسید ربات", entry_fee=200)
        session.add_all([link, event])
        session.flush()
        session.add(
            Registration(event_id=event.id, guest_id=guest_profile.id, source="telegram")
        )
        session.flush()
        link_id = link.id
        guest_id = guest_profile.id
        event_id = event.id

    with factory() as session:
        actor = bot_guest_context(session.get(BotLink, link_id))
        independent_key = "bot:telegram:pay:independent-nonce"
        independent = asyncio.run(
            submit(
                empty_request(),
                session,
                actor,
                event_id=None,
                amount=100,
                tracking_code="BOT-INDEPENDENT",
                receipt=None,
                key=independent_key,
                source="telegram",
            )
        )
        replay = asyncio.run(
            submit(
                empty_request(),
                session,
                actor,
                event_id=None,
                amount=100,
                tracking_code="BOT-INDEPENDENT",
                receipt=None,
                key=independent_key,
                source="telegram",
            )
        )
        assert replay == independent
        linked = asyncio.run(
            submit(
                empty_request(),
                session,
                actor,
                event_id=event_id,
                amount=200,
                tracking_code="BOT-EVENT",
                receipt=None,
                key="bot:telegram:pay:event-nonce",
                source="telegram",
            )
        )
        assert {row["id"] for row in list_mine(session, actor)} == {
            independent["id"],
            linked["id"],
        }

    with factory() as session:
        rows = session.scalars(select(PaymentSubmission).order_by(PaymentSubmission.id)).all()
        assert len(rows) == 2
        assert all(row.guest_id == guest_id and row.source == "telegram" for row in rows)
        assert rows[0].idempotency_key == hashlib.sha256(
            f"{guest_id}:{independent_key}".encode()
        ).hexdigest()
        assert rows[1].event_id == event_id
        requests = session.scalars(
            select(IdempotencyRequest).where(IdempotencyRequest.operation == "payment.submit")
        ).all()
        assert len(requests) == 2
        assert all(
            row.actor_type == "bot_guest" and row.actor_id == guest_id for row in requests
        )
        audits = session.scalars(
            select(AuditLog).where(AuditLog.action == "payment.submit")
        ).all()
        assert len(audits) == 2
        assert all(row.actor_type == "bot_guest" and row.actor_id == guest_id for row in audits)
        assert all(
            row.metadata_json
            == {
                "channel": "telegram",
                "bot_link_id": link_id,
                "platform_user_id": 7101,
            }
            for row in audits
        )
        assert session.scalar(select(func.count()).select_from(GuestAccount)) == 0


def test_web_payment_hash_actor_and_source_remain_compatible(
    management_environment,  # noqa: F811
):
    engine, settings = management_environment
    key = "web-payment-compatibility"
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        guest_id = guest(client, "09120000402")
        created = web_submit(client, "/api/me/payments", key, code="WEB-COMPATIBLE")
        assert created.status_code == 201, created.text
        assert web_submit(client, "/api/me/payments", key, code="WEB-COMPATIBLE").json() == (
            created.json()
        )

    factory = build_session_factory(engine)
    with factory() as session:
        account = session.scalar(select(GuestAccount).where(GuestAccount.guest_id == guest_id))
        payment = session.scalar(
            select(PaymentSubmission).where(PaymentSubmission.tracking_code == "WEB-COMPATIBLE")
        )
        assert payment.idempotency_key == hashlib.sha256(
            f"{account.id}:{key}".encode()
        ).hexdigest()
        assert payment.source == "web"
        request = session.scalar(
            select(IdempotencyRequest).where(
                IdempotencyRequest.operation == "payment.submit",
                IdempotencyRequest.key == key,
            )
        )
        assert request.actor_type == "guest"
        assert request.actor_id == account.id
        audit = session.scalar(select(AuditLog).where(AuditLog.action == "payment.submit"))
        assert audit.actor_type == "guest"
        assert audit.actor_id == account.id
        assert audit.metadata_json == {"channel": "web"}
