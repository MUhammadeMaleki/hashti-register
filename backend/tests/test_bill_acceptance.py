"""Local-only acceptance of the financial table to message-history journey."""

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_management import login, management_environment, write_headers  # noqa: F401
from test_message_previews import _seed

from app.bot.clients.base import BotDeliveryError
from app.core.database import build_session_factory
from app.main import create_app
from app.models import EventCharge, EventDiscount, EventMessageDelivery, WalletTransaction
from app.services.event_message_dispatch import dispatch_bot_event_messages


class _FakeBot:
    def __init__(self, *, failure: bool = False):
        self.failure = failure
        self.calls: list[tuple[int, str]] = []

    def send_message(self, chat_id, text, *, parse_mode=None, reply_markup=None):
        self.calls.append((chat_id, text))
        if self.failure:
            raise BotDeliveryError("fake_rejection", permanent=True)
        return 101


def test_bill_selection_preview_dispatch_failure_and_history_are_finance_neutral(
    management_environment,  # noqa: F811
):
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, registrations = _seed(factory)
    enabled = settings.model_copy(update={"telegram_bot_enabled": True})
    app = create_app(enabled)
    financial_url = f"/api/admin/events/{event_id}/financial-registrations"
    with factory() as session:
        original_counts = (
            session.scalar(select(func.count()).select_from(EventCharge)),
            session.scalar(select(func.count()).select_from(EventDiscount)),
            session.scalar(select(func.count()).select_from(WalletTransaction)),
        )

    with TestClient(app, base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        page = client.get(financial_url, params={"filter": "debt"})
        assert page.status_code == 200
        row = next(item for item in page.json()["items"] if item["id"] == registrations[2])
        assert row["debt"] == 150
        assert row["wallet_balance"] == 0
        assert row["last_bill_message"] is None

        options = client.get(
            f"/api/admin/events/{event_id}/message-options",
            params={"registration_ids": registrations[2]},
        )
        assert options.status_code == 200
        preview = client.post(
            f"/api/admin/events/{event_id}/message-previews",
            headers=write_headers(client),
            json={"items": [{
                "registration_id": registrations[2],
                "kind": "combined",
                "channel": "telegram",
            }]},
        )
        assert preview.status_code == 201, preview.text
        assert preview.json()["channel_counts"]["telegram"] == 1
        assert "۱۵۰ تومان" in preview.json()["items"][0]["body_text"]
        batch_id = preview.json()["batch_id"]
        assert next(
            item for item in client.get(financial_url).json()["items"]
            if item["id"] == registrations[2]
        )["last_bill_message"] is None

        confirmation = client.post(
            f"/api/admin/events/{event_id}/message-batches/{batch_id}/confirm",
            headers=write_headers(client),
        )
        assert confirmation.status_code == 200, confirmation.text
        delivery_id = confirmation.json()["deliveries"][0]["id"]
        assert confirmation.json()["deliveries"][0]["status"] == "queued"
        history_url = (
            f"/api/admin/events/{event_id}/registrations/"
            f"{registrations[2]}/message-history"
        )
        assert client.get(history_url).json()["items"][0]["status"] == "queued"

        fake = _FakeBot(failure=True)
        outcome = dispatch_bot_event_messages(
            factory, settings=enabled, clients={"telegram": fake},
        )
        assert outcome["failed"] == 1
        assert len(fake.calls) == 1
        assert "۱۵۰ تومان" in fake.calls[0][1]
        assert client.get(history_url).json()["items"][0]["status"] == "failed"
        updated = client.get(financial_url).json()["items"]
        assert next(item for item in updated if item["id"] == registrations[2])[
            "last_bill_message"
        ]["status"] == "failed"
        assert dispatch_bot_event_messages(
            factory, settings=enabled, clients={"telegram": fake},
        )["claimed"] == 0

    with factory() as session:
        assert session.get(EventMessageDelivery, delivery_id).attempt_count == 1
        assert original_counts == (
            session.scalar(select(func.count()).select_from(EventCharge)),
            session.scalar(select(func.count()).select_from(EventDiscount)),
            session.scalar(select(func.count()).select_from(WalletTransaction)),
        )
