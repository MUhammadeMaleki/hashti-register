"""Real PostgreSQL schema and invariant tests for CAMP-01 campaign tables."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from test_management import management_environment  # noqa: F401

from app.core.database import build_session_factory
from app.models import (
    BotLink,
    Campaign,
    CampaignAttempt,
    CampaignDelivery,
    Event,
    Guest,
    Registration,
    User,
)


def _seed_basics(session):
    now = datetime.now(UTC)
    admin = User(
        username="camp_admin",
        password_hash="x",
        full_name="مدیر کمپین",
        role="super_admin",
        is_active=True,
    )
    event = Event(
        event_number=901,
        title="هشتی کمپین",
        time_mode="tba",
        location_mode="tba",
        entry_fee=50_000,
        registration_status="open",
    )
    guest = Guest(first_name="سارا", last_name="احمدی", phone="09129010001")
    session.add_all([admin, event, guest])
    session.flush()
    bot_link = BotLink(
        platform="telegram",
        platform_user_id=77001,
        platform_chat_id=77001,
        actor_type="guest",
        guest_id=guest.id,
        linked_via="web_token",
    )
    session.add(bot_link)
    session.flush()
    return admin, event, guest, bot_link, now


def test_campaign_schema_constraints_and_sms_sequence(management_environment):  # noqa: F811
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        admin, event, guest, bot_link, now = _seed_basics(session)

        # SMS local_id sequence starts at 1_000_000_000 (isolated from event_message_deliveries.id)
        seq1 = session.execute(text("SELECT nextval('campaign_sms_local_id_seq')")).scalar_one()
        seq2 = session.execute(text("SELECT nextval('campaign_sms_local_id_seq')")).scalar_one()
        assert seq1 == 1_000_000_000
        assert seq2 == 1_000_000_001

        # General campaign cannot set target_event_id or include_poster
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                Campaign(
                    title="bad general",
                    kind="general",
                    target_event_id=event.id,
                    message_template="سلام",
                    draft_json={},
                    created_by=admin.id,
                    expires_at=now + timedelta(minutes=30),
                )
            )
            session.flush()

        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                Campaign(
                    title="bad general poster",
                    kind="general",
                    include_poster=True,
                    message_template="سلام",
                    draft_json={},
                    created_by=admin.id,
                    expires_at=now + timedelta(minutes=30),
                )
            )
            session.flush()

        # Valid event_invite campaign
        camp = Campaign(
            title="دعوت هشتی ۹۰۱",
            kind="event_invite",
            target_event_id=event.id,
            include_poster=True,
            message_template="سلام {نام}",
            draft_json={"selections": []},
            created_by=admin.id,
            expires_at=now + timedelta(minutes=30),
        )
        session.add(camp)
        session.flush()

        # SMS delivery requires sms_local_id and NULL bot_link_id
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                CampaignDelivery(
                    campaign_id=camp.id,
                    guest_id=guest.id,
                    channel="sms",
                    bot_link_id=None,
                    sms_local_id=None,
                    destination_snapshot="09129010001",
                    body_text="سلام",
                )
            )
            session.flush()

        sms_delivery = CampaignDelivery(
            campaign_id=camp.id,
            guest_id=guest.id,
            channel="sms",
            bot_link_id=None,
            sms_local_id=seq1,
            destination_snapshot="09129010001",
            body_text="سلام",
        )
        tg_delivery = CampaignDelivery(
            campaign_id=camp.id,
            guest_id=guest.id,
            channel="telegram",
            bot_link_id=bot_link.id,
            sms_local_id=None,
            destination_snapshot="77001",
            body_text="سلام",
        )
        session.add_all([sms_delivery, tg_delivery])
        session.flush()

        # Duplicate (campaign_id, guest_id, channel) rejected
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                CampaignDelivery(
                    campaign_id=camp.id,
                    guest_id=guest.id,
                    channel="telegram",
                    bot_link_id=bot_link.id,
                    sms_local_id=None,
                    destination_snapshot="77001",
                    body_text="تکراری",
                )
            )
            session.flush()

        # Attempt numbering works and rejects duplicate attempt_number
        session.add(
            CampaignAttempt(
                delivery_id=sms_delivery.id,
                attempt_number=1,
                trigger="initial",
                sms_local_id=seq1,
                outcome="failed",
                error_code="sms_status_11",
            )
        )
        session.flush()
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                CampaignAttempt(
                    delivery_id=sms_delivery.id,
                    attempt_number=1,
                    trigger="manual_retry",
                    outcome="processing",
                )
            )
            session.flush()

        # Registration campaign attribution constraint
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                Registration(
                    event_id=event.id,
                    guest_id=guest.id,
                    source="public",
                    source_campaign_id=camp.id,
                    source_campaign_channel=None,
                )
            )
            session.flush()

        reg = Registration(
            event_id=event.id,
            guest_id=guest.id,
            source="public",
            source_campaign_id=camp.id,
            source_campaign_channel="sms",
        )
        session.add(reg)
        session.flush()
        assert reg.source_campaign_id == camp.id
        assert reg.source_campaign_channel == "sms"
