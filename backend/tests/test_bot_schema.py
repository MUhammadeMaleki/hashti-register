from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import insert, inspect
from sqlalchemy.exc import IntegrityError

from app.models import (
    AuditLog,
    BotConversation,
    BotLink,
    BotLinkToken,
    BotOutbox,
    BotProcessedUpdate,
    Event,
    Guest,
    PaymentSubmission,
    Registration,
    User,
    Wallet,
    WalletTransaction,
)
from app.repositories import bot as bot_repository


def expect_rejected(session, item):
    with pytest.raises(IntegrityError), session.begin_nested():
        session.add(item)
        session.flush()


def guest_link(guest_id: int, platform_user_id: int = 1001) -> BotLink:
    return BotLink(
        platform="telegram",
        platform_user_id=platform_user_id,
        platform_chat_id=2001,
        actor_type="guest",
        guest_id=guest_id,
        linked_via="share_contact",
    )


def test_bot_sources_and_actor_type_are_accepted(db_session):
    user = User(
        username="bot-schema-admin", full_name="مدیر", password_hash="hash", role="super_admin"
    )
    guests = [
        Guest(first_name="مهمان", last_name=str(index), phone=f"0912000010{index}")
        for index in range(2)
    ]
    db_session.add_all([user, *guests])
    db_session.flush()
    event = Event(event_number=901, title="رویداد ربات", entry_fee=100)
    db_session.add(event)
    db_session.flush()
    registrations = [
        Registration(event_id=event.id, guest_id=guest.id, source=source)
        for guest, source in zip(guests, ["telegram", "bale"], strict=True)
    ]
    db_session.add_all(registrations)
    db_session.flush()

    payment = PaymentSubmission(
        guest_id=guests[0].id,
        amount=100,
        tracking_code="bot-payment",
        idempotency_key="bot-payment-1",
        source="telegram",
    )
    default_payment = PaymentSubmission(
        guest_id=guests[1].id,
        amount=100,
        tracking_code="web-payment",
        idempotency_key="web-payment-1",
    )
    db_session.add_all([payment, default_payment])
    db_session.flush()
    assert default_payment.source == "web"

    wallet = Wallet(guest_id=guests[0].id, balance=100)
    db_session.add(wallet)
    db_session.flush()
    db_session.add(
        WalletTransaction(
            wallet_id=wallet.id,
            type="settlement",
            amount=-100,
            registration_id=registrations[0].id,
            actor_type="bot_guest",
            actor_id=guests[0].id,
            idempotency_key="bot-settlement-1",
        )
    )
    db_session.add(
        AuditLog(
            actor_type="bot_guest",
            actor_id=guests[0].id,
            action="registration_created",
            entity_type="registration",
            entity_id=registrations[0].id,
        )
    )
    db_session.flush()

    expect_rejected(
        db_session,
        PaymentSubmission(
            guest_id=guests[0].id,
            amount=100,
            tracking_code="bad-source",
            idempotency_key="bad-source-1",
            source="admin",
        ),
    )


def test_active_link_uniqueness_revocation_and_repositories(db_session):
    guests = [
        Guest(first_name="اتصال", last_name=str(index), phone=f"0912000020{index}")
        for index in range(2)
    ]
    db_session.add_all(guests)
    db_session.flush()
    original = guest_link(guests[0].id)
    bot_repository.add(db_session, original)
    bot_repository.flush(db_session)

    expect_rejected(db_session, guest_link(guests[1].id))
    expect_rejected(db_session, guest_link(guests[0].id, platform_user_id=1002))
    expect_rejected(
        db_session,
        BotLink(
            platform="telegram",
            platform_user_id=1003,
            platform_chat_id=2001,
            actor_type="user",
            guest_id=guests[0].id,
            linked_via="web_token",
        ),
    )

    original.revoked_at = datetime.now(UTC)
    original.revoked_reason = "replaced"
    db_session.flush()
    replacement = guest_link(guests[0].id)
    bot_repository.add(db_session, replacement)
    bot_repository.flush(db_session)

    assert bot_repository.get_link(db_session, replacement.id) is replacement
    assert bot_repository.link_for_update(db_session, replacement.id) is replacement
    assert (
        bot_repository.active_link_for_platform_user(db_session, "telegram", 1001, "guest")
        is replacement
    )
    assert bot_repository.active_link_for_guest(db_session, "telegram", guests[0].id) is replacement
    assert bot_repository.active_link_for_user(db_session, "telegram", guests[0].id) is None


def test_token_conversation_processed_update_and_outbox(db_session):
    user = User(username="bot-repo-user", full_name="دبیر", password_hash="hash", role="secretary")
    db_session.add(user)
    db_session.flush()
    link = BotLink(
        platform="bale",
        platform_user_id=3001,
        platform_chat_id=4001,
        actor_type="user",
        user_id=user.id,
        linked_via="admin_token",
    )
    token = BotLinkToken(
        token_hash="a" * 64,
        platform="bale",
        actor_type="user",
        user_id=user.id,
        issued_by_type="user",
        issued_by_id=user.id,
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
    )
    conversation = BotConversation(
        platform="bale", chat_id=4001, expires_at=datetime.now(UTC) + timedelta(hours=1)
    )
    processed = BotProcessedUpdate(platform="bale", update_id=5001, status="processing")
    db_session.add_all([link, token, conversation, processed])
    db_session.flush()
    outbox = BotOutbox(
        dedup_key="registration:1:1",
        platform="bale",
        bot_link_id=link.id,
        chat_id=4001,
        event_type="registration_created",
        ref_entity_type="registration",
        ref_entity_id=1,
        payload_json={"count": 1},
    )
    db_session.add(outbox)
    db_session.flush()

    assert conversation.state == "IDLE"
    assert conversation.payload_json == {}
    assert conversation.link_code_failed_attempts == 0
    assert outbox.status == "pending"
    assert outbox.attempt_count == 0
    assert bot_repository.token_by_hash(db_session, "a" * 64, lock=True) is token
    assert bot_repository.conversation_by_chat(db_session, "bale", 4001, lock=True) is conversation
    assert bot_repository.processed_update_by_id(db_session, "bale", 5001, lock=True) is processed
    assert bot_repository.outbox_by_dedup_key(db_session, "registration:1:1", lock=True) is outbox

    expect_rejected(
        db_session,
        BotConversation(
            platform="bale", chat_id=4001, expires_at=datetime.now(UTC) + timedelta(hours=1)
        ),
    )
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.execute(
            insert(BotProcessedUpdate).values(
                platform="bale", update_id=5001, status="processed"
            )
        )
    expect_rejected(
        db_session,
        BotOutbox(
            dedup_key="registration:1:1",
            platform="bale",
            bot_link_id=link.id,
            chat_id=4001,
            event_type="registration_created",
            ref_entity_type="registration",
            ref_entity_id=1,
            payload_json={},
        ),
    )


def test_bot_indexes_and_domain_check_constraints_exist(db_session):
    inspector = inspect(db_session.connection())
    link_indexes = {index["name"]: index for index in inspector.get_indexes("bot_links")}
    assert {
        "uq_bot_links_active_platform_user_actor",
        "uq_bot_links_active_guest",
        "uq_bot_links_active_user",
        "ix_bot_links_guest",
    }.issubset(link_indexes)
    assert all(
        link_indexes[name]["unique"]
        for name in (
            "uq_bot_links_active_platform_user_actor",
            "uq_bot_links_active_guest",
            "uq_bot_links_active_user",
        )
    )

    outbox_indexes = {index["name"] for index in inspector.get_indexes("bot_outbox")}
    assert {"ix_bot_outbox_ready", "ix_bot_outbox_event_ref"}.issubset(outbox_indexes)
    processed_indexes = {index["name"] for index in inspector.get_indexes("bot_processed_updates")}
    assert {
        "ix_bot_processed_updates_platform_status_update",
        "ix_bot_processed_updates_status_updated",
    }.issubset(processed_indexes)

    payment_source = next(
        column
        for column in inspector.get_columns("payment_submissions")
        if column["name"] == "source"
    )
    assert payment_source["default"] == "'web'::character varying"
    assert inspector.get_check_constraints("idempotency_requests") == []
