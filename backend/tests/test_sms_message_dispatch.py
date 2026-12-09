"""SMS queue integration uses a fake provider and never makes network calls."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from test_management import login, management_environment, write_headers  # noqa: F401
from test_message_previews import _seed

from app.core.database import build_session_factory
from app.main import create_app
from app.models import EventCharge, EventMessageAttempt, EventMessageDelivery
from app.services.kavenegar import KavenegarError, SmsResult
from app.services.sms_message_dispatch import (
    dispatch_sms_event_messages,
    reconcile_sms_statuses,
)


class FakeSmsClient:
    def __init__(self, *, send_result=None, status_result=None):
        self.send_result = send_result or SmsResult("88", 1)
        self.status_result = status_result or SmsResult("88", 10)
        self.send_calls = []
        self.status_calls = []

    def send_sms(self, *, local_id, receptor, message):
        self.send_calls.append((local_id, receptor, message))
        if isinstance(self.send_result, Exception):
            raise self.send_result
        return self.send_result

    def get_status(self, *, message_id=None, local_id=None):
        self.status_calls.append((message_id, local_id))
        if isinstance(self.status_result, Exception):
            raise self.status_result
        return self.status_result


def _queue(client, event_id, registration_id):
    preview = client.post(
        f"/api/admin/events/{event_id}/message-previews",
        headers=write_headers(client),
        json={"items": [{
            "registration_id": registration_id, "channel": "sms", "kind": "bill",
        }]},
    )
    assert preview.status_code == 201, preview.text
    confirmed = client.post(
        f"/api/admin/events/{event_id}/message-batches/{preview.json()['batch_id']}/confirm",
        headers=write_headers(client),
    )
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()["deliveries"][0]["id"]


def _environment(fixture_data):
    engine, settings = fixture_data
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    return factory, settings.model_copy(update={"kavenegar_enabled": True}), event_id, ids


def test_sms_accepted_then_delivered_without_duplicate_send(management_environment):  # noqa: F811
    factory, settings, event_id, ids = _environment(management_environment)
    with TestClient(create_app(settings), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        delivery_id = _queue(client, event_id, ids[0])
    fake = FakeSmsClient()
    result = dispatch_sms_event_messages(factory, settings=settings, client=fake)
    assert result["sent"] == 1
    assert result["delivered"] == 0
    assert fake.send_calls[0][0:2] == (delivery_id, "09123456780")
    assert "۱۲۰ تومان" in fake.send_calls[0][2]
    assert dispatch_sms_event_messages(factory, settings=settings, client=fake)["claimed"] == 0
    assert len(fake.send_calls) == 1
    with factory() as session:
        delivery = session.get(EventMessageDelivery, delivery_id)
        assert delivery.status == "sent"
        assert delivery.provider_message_id == "88"
        assert delivery.provider_status == "1"
        assert delivery.delivered_at is None
        attempt = session.scalar(select(EventMessageAttempt).where(
            EventMessageAttempt.delivery_id == delivery_id,
        ))
        assert attempt.outcome == "sent"
    fake.status_result = SmsResult("88", 100)
    assert reconcile_sms_statuses(factory, client=fake)["unchanged"] == 1
    with factory() as session:
        assert session.get(EventMessageDelivery, delivery_id).status == "sent"
    fake.status_result = SmsResult("88", 10)
    result = reconcile_sms_statuses(factory, client=fake)
    assert result["delivered"] == 1
    assert fake.status_calls == [("88", None), ("88", None)]
    with factory() as session:
        delivery = session.get(EventMessageDelivery, delivery_id)
        assert delivery.status == "delivered"
        assert delivery.delivered_at is not None
        assert delivery.provider_status == "10"


def test_ambiguous_send_is_queried_by_localid_and_never_resent(management_environment):  # noqa: F811
    factory, settings, event_id, ids = _environment(management_environment)
    with TestClient(create_app(settings), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        delivery_id = _queue(client, event_id, ids[2])
    fake = FakeSmsClient(
        send_result=KavenegarError("sms_network_unknown", uncertain=True),
        status_result=SmsResult("91", 10),
    )
    assert dispatch_sms_event_messages(factory, settings=settings, client=fake)["unknown"] == 1
    assert dispatch_sms_event_messages(factory, settings=settings, client=fake)["claimed"] == 0
    assert len(fake.send_calls) == 1
    assert reconcile_sms_statuses(factory, client=fake)["delivered"] == 1
    assert fake.status_calls == [(None, delivery_id)]
    with factory() as session:
        delivery = session.get(EventMessageDelivery, delivery_id)
        assert delivery.status == "delivered"
        assert delivery.provider_message_id == "91"
        assert delivery.attempt_count == 1


def test_provider_rejection_and_non_delivery_are_failed(management_environment):  # noqa: F811
    factory, settings, event_id, ids = _environment(management_environment)
    with TestClient(create_app(settings), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        rejected_id = _queue(client, event_id, ids[0])
    rejected = FakeSmsClient(send_result=KavenegarError("sms_api_420", uncertain=False))
    assert dispatch_sms_event_messages(factory, settings=settings, client=rejected)["failed"] == 1
    with factory() as session:
        assert session.get(EventMessageDelivery, rejected_id).last_error == "sms_api_420"
    with TestClient(create_app(settings), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        sent_id = _queue(client, event_id, ids[2])
    fake = FakeSmsClient(status_result=SmsResult("88", 11))
    assert dispatch_sms_event_messages(factory, settings=settings, client=fake)["sent"] == 1
    assert reconcile_sms_statuses(factory, client=fake)["failed"] == 1
    with factory() as session:
        assert session.get(EventMessageDelivery, sent_id).last_error == "sms_status_11"


def test_changed_finance_marks_sms_stale_without_network(management_environment):  # noqa: F811
    factory, settings, event_id, ids = _environment(management_environment)
    with TestClient(create_app(settings), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        delivery_id = _queue(client, event_id, ids[2])
    with factory() as session, session.begin():
        session.add(EventCharge(
            registration_id=ids[2], type="order", amount=1,
            description="تغییر پس از تأیید", created_by=1,
        ))
    fake = FakeSmsClient()
    assert dispatch_sms_event_messages(factory, settings=settings, client=fake)["stale"] == 1
    assert fake.send_calls == []
    with factory() as session:
        assert session.get(EventMessageDelivery, delivery_id).status == "stale"


def test_expired_unknown_is_not_queried_or_retried(management_environment):  # noqa: F811
    factory, settings, event_id, ids = _environment(management_environment)
    with TestClient(create_app(settings), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        delivery_id = _queue(client, event_id, ids[2])
    fake = FakeSmsClient(send_result=KavenegarError("sms_network_unknown", uncertain=True))
    assert dispatch_sms_event_messages(factory, settings=settings, client=fake)["unknown"] == 1
    with factory() as session, session.begin():
        delivery = session.get(EventMessageDelivery, delivery_id)
        delivery.updated_at = datetime.now(UTC) - timedelta(hours=13)
    assert reconcile_sms_statuses(factory, client=fake)["expired"] == 1
    assert fake.status_calls == []
    assert dispatch_sms_event_messages(factory, settings=settings, client=fake)["claimed"] == 0
