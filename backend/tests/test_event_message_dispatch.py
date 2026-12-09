"""Confirmed bot messages are checked again, then sent at most once."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_management import login, management_environment, write_headers  # noqa: F401
from test_message_previews import _seed

from app.bot.clients.base import BotDeliveryError
from app.core.database import build_session_factory
from app.main import create_app
from app.models import (
    BotLink,
    EventCharge,
    EventMessageAttempt,
    EventMessageDelivery,
    Registration,
)
from app.services.event_message_dispatch import (
    _format_bot_message,
    dispatch_bot_event_messages,
    event_message_queue_health,
)


class FakeBotClient:
    def __init__(self, *, result: int | Exception = 77):
        self.result = result
        self.calls: list[tuple[int, str, str | None]] = []
        self.markups = []

    def send_message(self, chat_id, text, *, parse_mode=None, reply_markup=None):
        self.calls.append((chat_id, text, parse_mode))
        self.markups.append(reply_markup)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_bot_message_bold_is_escaped_for_html_and_plain_text_is_unchanged():
    assert _format_bot_message("سلام **«هشتی <آزمایشی>»** & دوستان") == (
        "سلام <b>«هشتی &lt;آزمایشی&gt;»</b> &amp; دوستان", "HTML",
    )
    assert _format_bot_message("سلام «هشتی»") == ("سلام «هشتی»", None)


def test_dispatch_editable_bill_formats_bold_event_name(management_environment):  # noqa: F811
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    enabled = settings.model_copy(update={"telegram_bot_enabled": True})
    with TestClient(create_app(enabled), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        preview = client.post(
            f"/api/admin/events/{event_id}/message-previews",
            headers=write_headers(client),
            json={
                "items": [{
                    "registration_id": ids[2], "channel": "telegram", "kind": "bill",
                }],
                "editable_text": "سلام {نام}، صورتحساب **«{هشتی}»** آماده است.",
            },
        )
        assert preview.status_code == 201, preview.text
        confirmed = client.post(
            f"/api/admin/events/{event_id}/message-batches/{preview.json()['batch_id']}/confirm",
            headers=write_headers(client),
        )
        assert confirmed.status_code == 200, confirmed.text
    bot = FakeBotClient()
    result = dispatch_bot_event_messages(factory, settings=enabled, clients={"telegram": bot})
    assert result["sent"] == 1
    assert bot.calls[0][2] == "HTML"
    assert "<b>«هشتی" in bot.calls[0][1]
    assert "**" not in bot.calls[0][1]
    assert bot.markups[0]["inline_keyboard"][0][0]["callback_data"] == f"st:show:{ids[2]}"


def _queue(client, event_id, registration_id, *, channel="telegram", kind="combined"):
    preview = client.post(
        f"/api/admin/events/{event_id}/message-previews",
        headers=write_headers(client),
        json={"items": [{
            "registration_id": registration_id, "channel": channel, "kind": kind,
        }]},
    )
    assert preview.status_code == 201, preview.text
    batch_id = preview.json()["batch_id"]
    confirmed = client.post(
        f"/api/admin/events/{event_id}/message-batches/{batch_id}/confirm",
        headers=write_headers(client),
    )
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()["deliveries"][0]["id"]


def test_dispatch_bot_messages_uses_plain_text_and_records_sent_not_delivered(
    management_environment,  # noqa: F811
):
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    enabled = settings.model_copy(update={
        "telegram_bot_enabled": True, "bale_bot_enabled": True,
    })
    with factory() as session, session.begin():
        guest_id = session.get(Registration, ids[1]).guest_id
        session.add(BotLink(
            platform="bale", platform_user_id=1234, platform_chat_id=1234,
            actor_type="guest", guest_id=guest_id, linked_via="share_contact",
        ))
    with TestClient(create_app(enabled), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        telegram_id = _queue(client, event_id, ids[2])
        bale_id = _queue(client, event_id, ids[1], channel="bale", kind="survey")
    telegram = FakeBotClient(result=87)
    bale = FakeBotClient(result=91)
    result = dispatch_bot_event_messages(factory, settings=enabled, clients={
        "telegram": telegram, "bale": bale,
    })
    assert result == {"recovered": 0, "claimed": 2, "sent": 2,
                      "failed": 0, "unknown": 0, "stale": 0}
    assert telegram.calls[0][0] == 987654321
    assert "۱۵۰ تومان" in telegram.calls[0][1]
    assert telegram.calls[0][2] is None
    assert bale.calls[0][0] == 1234
    assert "بدهی" not in bale.calls[0][1]
    assert bale.markups == [None]
    assert dispatch_bot_event_messages(factory, settings=enabled, clients={
        "telegram": telegram, "bale": bale,
    })["claimed"] == 0
    assert len(telegram.calls) == len(bale.calls) == 1
    with factory() as session:
        for delivery_id, message_id in ((telegram_id, "87"), (bale_id, "91")):
            delivery = session.get(EventMessageDelivery, delivery_id)
            assert delivery.status == "sent"
            assert delivery.provider_message_id == message_id
            assert delivery.sent_at is not None
            assert delivery.delivered_at is None
            assert delivery.attempt_count == 1
            attempt = session.scalar(select(EventMessageAttempt).where(
                EventMessageAttempt.delivery_id == delivery_id,
            ))
            assert attempt.outcome == "sent"
            assert attempt.provider_message_id == message_id
        assert event_message_queue_health(session)["counts"]["sent"] == 2


def test_changed_finance_and_revoked_link_go_stale_without_network(
    management_environment,  # noqa: F811
):
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    enabled = settings.model_copy(update={"telegram_bot_enabled": True})
    with TestClient(create_app(enabled), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        first_id = _queue(client, event_id, ids[2])
        second_id = _queue(client, event_id, ids[2])
    with factory() as session, session.begin():
        session.add(EventCharge(
            registration_id=ids[2], type="order", amount=1,
            description="تغییر پس از تأیید", created_by=1,
        ))
    fake = FakeBotClient()
    result = dispatch_bot_event_messages(factory, settings=enabled,
                                         clients={"telegram": fake})
    assert result["stale"] == 2
    assert fake.calls == []
    with factory() as session:
        assert {session.get(EventMessageDelivery, delivery_id).status
                for delivery_id in (first_id, second_id)} == {"stale"}
        assert session.scalar(select(func.count()).select_from(EventMessageAttempt)) == 2

    # A fresh queue must also stop if the account is disconnected after confirmation.
    with factory() as session, session.begin():
        charge = session.scalar(select(EventCharge).where(
            EventCharge.description == "تغییر پس از تأیید",
        ))
        charge.is_cancelled = True
    with TestClient(create_app(enabled), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        third_id = _queue(client, event_id, ids[2])
    with factory() as session, session.begin():
        link = session.scalar(select(BotLink).where(
            BotLink.guest_id == session.get(Registration, ids[2]).guest_id,
        ))
        link.revoked_at = datetime.now(UTC)
    result = dispatch_bot_event_messages(factory, settings=enabled,
                                         clients={"telegram": fake})
    assert result["stale"] == 1
    assert fake.calls == []
    with factory() as session:
        assert session.get(EventMessageDelivery, third_id).status == "stale"


def test_permanent_failure_and_ambiguous_result_are_not_retried(
    management_environment,  # noqa: F811
):
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    enabled = settings.model_copy(update={"telegram_bot_enabled": True})
    with TestClient(create_app(enabled), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        delivery_id = _queue(client, event_id, ids[2])
    permanent = FakeBotClient(result=BotDeliveryError(
        "do not expose provider text", permanent=True, status_code=403,
    ))
    result = dispatch_bot_event_messages(factory, settings=enabled,
                                         clients={"telegram": permanent})
    assert result["failed"] == 1
    with factory() as session:
        row = session.get(EventMessageDelivery, delivery_id)
        assert row.status == "failed"
        assert row.last_error == "bot_api_403"
        assert "do not expose" not in str(row.last_error)
    with TestClient(create_app(enabled), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        unknown_id = _queue(client, event_id, ids[2])
    ambiguous = FakeBotClient(result=BotDeliveryError(
        "socket timed out", permanent=False,
    ))
    result = dispatch_bot_event_messages(factory, settings=enabled,
                                         clients={"telegram": ambiguous})
    assert result["unknown"] == 1
    assert dispatch_bot_event_messages(factory, settings=enabled,
                                       clients={"telegram": ambiguous})["claimed"] == 0
    assert len(ambiguous.calls) == 1
    with factory() as session:
        row = session.get(EventMessageDelivery, unknown_id)
        assert row.status == "unknown"
        assert row.attempt_count == 1
        assert session.scalar(select(EventMessageAttempt.outcome).where(
            EventMessageAttempt.delivery_id == unknown_id,
        )) == "unknown"

    with TestClient(create_app(enabled), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        missing_id = _queue(client, event_id, ids[2])
    no_message_id = FakeBotClient(result=0)
    result = dispatch_bot_event_messages(factory, settings=enabled,
                                         clients={"telegram": no_message_id})
    assert result["unknown"] == 1
    with factory() as session:
        assert session.get(EventMessageDelivery, missing_id).status == "unknown"


def test_stuck_processing_becomes_unknown_not_retried(management_environment):  # noqa: F811
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    enabled = settings.model_copy(update={"telegram_bot_enabled": True})
    with TestClient(create_app(enabled), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        delivery_id = _queue(client, event_id, ids[2])
    old = datetime.now(UTC) - timedelta(hours=1)
    with factory() as session, session.begin():
        row = session.get(EventMessageDelivery, delivery_id)
        row.status = "processing"
        row.attempt_count = 1
        row.updated_at = old
        session.add(EventMessageAttempt(
            delivery_id=delivery_id, attempt_number=1,
            started_at=old, outcome="processing",
        ))
    fake = FakeBotClient()
    result = dispatch_bot_event_messages(factory, settings=enabled,
                                         clients={"telegram": fake})
    assert result["recovered"] == 1
    assert result["claimed"] == 0
    assert fake.calls == []
    with factory() as session:
        assert session.get(EventMessageDelivery, delivery_id).status == "unknown"
        assert session.scalar(select(EventMessageAttempt.outcome).where(
            EventMessageAttempt.delivery_id == delivery_id,
        )) == "unknown"


def test_one_recipient_failure_does_not_block_another(management_environment):  # noqa: F811
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    enabled = settings.model_copy(update={"telegram_bot_enabled": True})
    with factory() as session, session.begin():
        guest_id = session.get(Registration, ids[0]).guest_id
        session.add(BotLink(
            platform="telegram", platform_user_id=4444, platform_chat_id=4444,
            actor_type="guest", guest_id=guest_id, linked_via="share_contact",
        ))
    with TestClient(create_app(enabled), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        failed_id = _queue(client, event_id, ids[0], kind="bill")
        sent_id = _queue(client, event_id, ids[2])

    class MixedClient(FakeBotClient):
        def send_message(self, chat_id, text, *, parse_mode=None, reply_markup=None):
            self.calls.append((chat_id, text, parse_mode))
            if chat_id == 4444:
                raise BotDeliveryError("blocked", permanent=True, status_code=403)
            return 82

    fake = MixedClient()
    result = dispatch_bot_event_messages(factory, settings=enabled,
                                         clients={"telegram": fake})
    assert result["claimed"] == 2
    assert result["failed"] == 1
    assert result["sent"] == 1
    assert len(fake.calls) == 2
    with factory() as session:
        assert session.get(EventMessageDelivery, failed_id).status == "failed"
        assert session.get(EventMessageDelivery, sent_id).status == "sent"


def test_locked_delivery_is_skipped_until_claimed_by_another_run(
    management_environment,  # noqa: F811
):
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    enabled = settings.model_copy(update={"telegram_bot_enabled": True})
    with TestClient(create_app(enabled), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        delivery_id = _queue(client, event_id, ids[2])
    fake = FakeBotClient()
    with factory() as holding, holding.begin():
        holding.scalar(select(EventMessageDelivery).where(
            EventMessageDelivery.id == delivery_id,
        ).with_for_update())
        assert dispatch_bot_event_messages(factory, settings=enabled,
                                           clients={"telegram": fake})["claimed"] == 0
    assert dispatch_bot_event_messages(factory, settings=enabled,
                                       clients={"telegram": fake})["sent"] == 1
    assert len(fake.calls) == 1
