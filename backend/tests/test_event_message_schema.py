from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.models import (
    Event,
    EventCharge,
    EventMessageAttempt,
    EventMessageBatch,
    EventMessageDelivery,
    Guest,
    Registration,
    User,
    Wallet,
)
from app.services.finance import registration_finance


def expect_rejected(session, item) -> None:
    with pytest.raises(IntegrityError), session.begin_nested():
        session.add(item)
        session.flush()


def test_message_schema_preserves_finance_and_rejects_duplicate_delivery(db_session):
    user = User(
        username="message-schema-admin",
        full_name="مدیر",
        password_hash="hash",
        role="super_admin",
    )
    guests = [
        Guest(first_name="مهمان", last_name=str(index), phone=f"0912111000{index}")
        for index in range(2)
    ]
    db_session.add_all([user, *guests])
    db_session.flush()
    event = Event(
        event_number=990001,
        title="هشتی آزمایشی پیام",
        entry_fee=200_000,
        survey_url="https://survey.example.test/hashti",
    )
    db_session.add(event)
    db_session.flush()
    registration = Registration(event_id=event.id, guest_id=guests[0].id, source="admin")
    wallet = Wallet(guest_id=guests[0].id, balance=500_000)
    db_session.add_all([registration, wallet])
    db_session.flush()
    charge = EventCharge(
        registration_id=registration.id,
        type="entry",
        description="هزینهٔ ورود",
        amount=200_000,
        created_by=user.id,
    )
    db_session.add(charge)
    db_session.flush()
    before = registration_finance(db_session, registration.id)

    batch = EventMessageBatch(
        event_id=event.id,
        created_by=user.id,
        draft_json={"registration_ids": [registration.id]},
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
    )
    db_session.add(batch)
    db_session.flush()
    assert batch.status == "draft"

    delivery = EventMessageDelivery(
        batch_id=batch.id,
        registration_id=registration.id,
        guest_id=guests[0].id,
        kind="combined",
        channel="sms",
        destination_snapshot=guests[0].phone,
        body_text="متن تأییدشده",
        finance_snapshot_json={"debt": 200_000},
        survey_url_snapshot=event.survey_url,
    )
    db_session.add(delivery)
    db_session.flush()
    assert delivery.status == "queued"
    assert delivery.attempt_count == 0
    attempt = EventMessageAttempt(
        delivery_id=delivery.id, attempt_number=1, outcome="processing"
    )
    db_session.add(attempt)
    db_session.flush()

    expect_rejected(
        db_session,
        EventMessageDelivery(
            batch_id=batch.id,
            registration_id=registration.id,
            guest_id=guests[0].id,
            kind="combined",
            channel="sms",
            destination_snapshot=guests[0].phone,
            body_text="تکراری",
            finance_snapshot_json={"debt": 200_000},
            survey_url_snapshot=event.survey_url,
        ),
    )
    expect_rejected(
        db_session,
        EventMessageAttempt(delivery_id=delivery.id, attempt_number=1, outcome="failed"),
    )
    assert registration_finance(db_session, registration.id) == before
    assert wallet.balance == 500_000
    assert charge.amount == 200_000


@pytest.mark.parametrize(
    "kind,channel,finance,survey,bot_link_id",
    [
        ("unknown", "sms", {"debt": 1}, None, None),
        ("bill", "sms", None, None, None),
        ("survey", "sms", None, None, None),
        ("combined", "sms", {"debt": 1}, None, None),
        ("bill", "telegram", {"debt": 1}, None, None),
    ],
)
def test_invalid_message_delivery_is_rejected(
    db_session, kind, channel, finance, survey, bot_link_id
):
    user = User(
        username="message-invalid-admin",
        full_name="مدیر",
        password_hash="hash",
        role="super_admin",
    )
    guest = Guest(first_name="مهمان", last_name="تست", phone="09121110010")
    db_session.add_all([user, guest])
    db_session.flush()
    event = Event(event_number=990002, title="هشتی آزمایشی")
    db_session.add(event)
    db_session.flush()
    registration = Registration(event_id=event.id, guest_id=guest.id, source="admin")
    batch = EventMessageBatch(
        event_id=event.id,
        created_by=user.id,
        draft_json={},
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
    )
    db_session.add_all([registration, batch])
    db_session.flush()
    expect_rejected(
        db_session,
        EventMessageDelivery(
            batch_id=batch.id,
            registration_id=registration.id,
            guest_id=guest.id,
            bot_link_id=bot_link_id,
            kind=kind,
            channel=channel,
            destination_snapshot=guest.phone,
            body_text="متن",
            finance_snapshot_json=finance,
            survey_url_snapshot=survey,
        ),
    )


def test_migration_adds_message_schema_without_changing_existing_event(postgres_engine):
    configuration = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    with postgres_engine.connect() as connection:
        transaction = connection.begin()
        try:
            configuration.attributes["connection"] = connection
            command.downgrade(configuration, "b7d2f4a91c30")
            event_number = connection.execute(
                text("SELECT COALESCE(MAX(event_number), 0) + 1 FROM events")
            ).scalar_one()
            event_id = connection.execute(
                text(
                    "INSERT INTO events (event_number, title, entry_fee) "
                    "VALUES (:event_number, 'existing-event', 12345) RETURNING id"
                ),
                {"event_number": event_number},
            ).scalar_one()
            guest_id = connection.execute(
                text(
                    "INSERT INTO guests (first_name, last_name, phone) "
                    "VALUES ('existing', 'guest', :phone) RETURNING id"
                ),
                {"phone": f"091{uuid4().int % 100_000_000:08d}"},
            ).scalar_one()
            connection.execute(
                text("INSERT INTO wallets (guest_id, balance) VALUES (:guest_id, 12345)"),
                {"guest_id": guest_id},
            )
            bot_link_id = connection.execute(
                text(
                    "INSERT INTO bot_links "
                    "(platform, platform_user_id, platform_chat_id, "
                    "actor_type, guest_id, linked_via) "
                    "VALUES ('telegram', :platform_user_id, :platform_user_id, 'guest', "
                    ":guest_id, 'share_contact') RETURNING id"
                ),
                {"platform_user_id": uuid4().int % 1_000_000_000_000, "guest_id": guest_id},
            ).scalar_one()
            command.upgrade(configuration, "head")

            assert connection.execute(
                text("SELECT title, entry_fee, survey_url FROM events WHERE id = :id"),
                {"id": event_id},
            ).one() == ("existing-event", 12345, None)
            assert connection.execute(
                text("SELECT balance FROM wallets WHERE guest_id = :guest_id"),
                {"guest_id": guest_id},
            ).scalar_one() == 12345
            assert connection.execute(
                text("SELECT guest_id, platform FROM bot_links WHERE id = :id"),
                {"id": bot_link_id},
            ).one() == (guest_id, "telegram")
            assert {
                "event_message_batches",
                "event_message_deliveries",
                "event_message_attempts",
            } <= set(inspect(connection).get_table_names())
        finally:
            transaction.rollback()


def test_full_migration_chain_succeeds_in_empty_isolated_schema(postgres_engine):
    configuration = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    schema_name = f"bill01_smoke_{uuid4().hex[:12]}"
    with postgres_engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.exec_driver_sql(f'CREATE SCHEMA "{schema_name}"')
            connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema_name}"')
            configuration.attributes["connection"] = connection
            command.upgrade(configuration, "head")
            assert connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one() == "b5f9d3e721a0"
            assert {
                "events",
                "event_message_batches",
                "event_message_deliveries",
                "event_message_attempts",
            } <= set(inspect(connection).get_table_names(schema=schema_name))
        finally:
            transaction.rollback()
