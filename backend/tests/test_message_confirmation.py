"""A draft is queued once, only while its recipient facts still match."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_management import login, management_environment, write_headers  # noqa: F401
from test_message_previews import _seed

from app.core.database import build_session_factory
from app.main import create_app
from app.models import (
    BotLink,
    Event,
    EventCharge,
    EventMessageAttempt,
    EventMessageBatch,
    EventMessageDelivery,
    Guest,
    Registration,
    Wallet,
    WalletTransaction,
)


def _preview(client, event_id, registration_id, *, kind="bill", channel="sms"):
    response = client.post(
        f"/api/admin/events/{event_id}/message-previews",
        headers=write_headers(client),
        json={"items": [{
            "registration_id": registration_id, "kind": kind, "channel": channel,
        }]},
    )
    assert response.status_code == 201, response.text
    return response.json()["batch_id"]


def _confirm(client, event_id, batch_id):
    return client.post(
        f"/api/admin/events/{event_id}/message-batches/{batch_id}/confirm",
        headers=write_headers(client),
    )


def test_confirm_is_atomic_idempotent_and_history_is_event_scoped(
    management_environment,  # noqa: F811
):
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    app = create_app(settings.model_copy(update={
        "kavenegar_enabled": True, "telegram_bot_enabled": True,
    }))
    with (
        TestClient(app, base_url="http://testserver") as assigned,
        TestClient(app, base_url="http://testserver") as unrelated,
        TestClient(app, base_url="http://testserver") as boss,
    ):
        login(assigned, "assigned", "assigned-password-123")
        login(unrelated, "unrelated", "unrelated-password-123")
        login(boss, "boss", "boss-password-123")
        batch_id = _preview(assigned, event_id, ids[2], kind="combined", channel="telegram")
        confirm_url = f"/api/admin/events/{event_id}/message-batches/{batch_id}/confirm"
        batch_url = f"/api/admin/events/{event_id}/message-batches/{batch_id}"
        history_url = (
            f"/api/admin/events/{event_id}/registrations/{ids[2]}/message-history"
        )
        assert unrelated.get(batch_url).status_code == 403
        assert unrelated.get(history_url).status_code == 403
        assert assigned.post(confirm_url).status_code == 403  # CSRF / Origin
        first = _confirm(assigned, event_id, batch_id)
        assert first.status_code == 200, first.text
        assert first.json()["status"] == "queued"
        delivery = first.json()["deliveries"][0]
        assert delivery["status"] == "queued"
        assert delivery["registration_id"] == ids[2]
        assert delivery["finance_snapshot"]["debt"] == 150
        assert delivery["attempts"] == []
        assert "987654321" not in first.text
        assert _confirm(assigned, event_id, batch_id).json() == first.json()
        assert _confirm(boss, event_id, batch_id).json() == first.json()
        assert assigned.get(batch_url).json() == first.json()
        assert assigned.get(history_url).json()["items"][0] == delivery
        assert assigned.get(history_url, params={"limit": 1, "offset": 1}).json()["items"] == []
        assert assigned.get(
            f"/api/admin/events/{event_id}/registrations/{ids[4]}/message-history"
        ).status_code == 404
        assert assigned.get(
            f"/api/admin/events/{event_id + 1}/message-batches/{batch_id}"
        ).status_code in {403, 404}

    with factory() as session, session.begin():
        assert session.scalar(select(func.count()).select_from(EventMessageDelivery)) == 1
        assert session.scalar(select(func.count()).select_from(WalletTransaction)) == 1
        assert session.scalar(select(Wallet.balance).join(Guest).where(
            Guest.phone == "09123456780"
        )) == 170
        stored = session.get(EventMessageDelivery, delivery["id"])
        stored.status = "failed"
        stored.attempt_count = 1
        stored.last_error = "provider_rejected"
        session.add(EventMessageAttempt(
            delivery_id=stored.id, attempt_number=1, outcome="failed",
            error_code="provider_rejected",
        ))
    with TestClient(app, base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        item = client.get(history_url).json()["items"][0]
        assert item["status"] == "failed"
        assert item["attempts"][0]["error_code"] == "provider_rejected"


def test_stale_preview_rejected_for_amount_attendance_survey_contact_and_expiry(
    management_environment,  # noqa: F811
):
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    app = create_app(settings.model_copy(update={
        "kavenegar_enabled": True, "telegram_bot_enabled": True,
    }))
    cases = [
        (ids[0], "bill", "sms", "amount"),
        (ids[1], "survey", "sms", "survey"),
        (ids[2], "combined", "telegram", "bot_link"),
        (ids[0], "bill", "sms", "phone"),
        (ids[0], "bill", "sms", "attendance"),
        (ids[0], "bill", "sms", "expiry"),
        (ids[0], "bill", "sms", "cancelled"),
    ]
    with TestClient(app, base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        for registration_id, kind, channel, change in cases:
            batch_id = _preview(client, event_id, registration_id, kind=kind, channel=channel)
            with factory() as session, session.begin():
                if change == "amount":
                    session.add(EventCharge(
                        registration_id=registration_id, type="order", amount=1,
                        description="تغییر پس از پیش‌نمایش", created_by=1,
                    ))
                elif change == "survey":
                    session.get(Event, event_id).survey_url = "https://survey.example.org/new"
                elif change == "bot_link":
                    guest_id = session.get(Registration, registration_id).guest_id
                    link = session.scalar(select(BotLink).where(BotLink.guest_id == guest_id))
                    assert link is not None
                    link.revoked_at = datetime.now(UTC)
                elif change == "phone":
                    guest_id = session.get(Registration, registration_id).guest_id
                    session.get(Guest, guest_id).phone = "09129999999"
                elif change == "attendance":
                    session.get(Registration, registration_id).attendance = "absent_kept"
                elif change == "expiry":
                    session.get(EventMessageBatch, batch_id).expires_at = (
                        datetime.now(UTC) - timedelta(seconds=1)
                    )
                elif change == "cancelled":
                    session.get(Event, event_id).is_cancelled = True
            response = _confirm(client, event_id, batch_id)
            assert (response.status_code, response.json()["detail"]) == (
                409, "preview_stale",
            ), change
            with factory() as session:
                assert session.get(EventMessageBatch, batch_id).status == "draft"
                assert session.scalar(select(func.count()).select_from(EventMessageDelivery)) == 0
            # Restore test fixture for the next preview.
            with factory() as session, session.begin():
                if change == "amount":
                    charge = session.scalar(select(EventCharge).where(
                        EventCharge.description == "تغییر پس از پیش‌نمایش"
                    ))
                    charge.is_cancelled = True
                elif change == "survey":
                    session.get(Event, event_id).survey_url = "https://survey.example.org/form"
                elif change == "bot_link":
                    guest_id = session.get(Registration, registration_id).guest_id
                    session.scalar(select(BotLink).where(
                        BotLink.guest_id == guest_id
                    )).revoked_at = None
                elif change == "phone":
                    guest_id = session.get(Registration, registration_id).guest_id
                    session.get(Guest, guest_id).phone = "09123456780"
                elif change == "attendance":
                    session.get(Registration, registration_id).attendance = "present"
                elif change == "cancelled":
                    session.get(Event, event_id).is_cancelled = False


def test_only_draft_owner_or_manager_can_confirm(management_environment):  # noqa: F811
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    app = create_app(settings.model_copy(update={"kavenegar_enabled": True}))
    with TestClient(app, base_url="http://testserver") as assigned:
        login(assigned, "assigned", "assigned-password-123")
        batch_id = _preview(assigned, event_id, ids[0])
    # A second secretary is made eligible for this event, but does not own the draft.
    from app.models import EventSecretary, User

    with factory() as session, session.begin():
        other = session.scalar(select(User).where(User.username == "unrelated"))
        session.add(EventSecretary(event_id=event_id, user_id=other.id))
    with TestClient(app, base_url="http://testserver") as other_client:
        login(other_client, "unrelated", "unrelated-password-123")
        assert _confirm(other_client, event_id, batch_id).status_code == 403
        assert other_client.get(
            f"/api/admin/events/{event_id}/message-batches/{batch_id}"
        ).status_code == 403
    with TestClient(app, base_url="http://testserver") as boss:
        login(boss, "boss", "boss-password-123")
        assert _confirm(boss, event_id, batch_id).status_code == 200


def test_one_stale_recipient_rejects_entire_batch(management_environment):  # noqa: F811
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    app = create_app(settings.model_copy(update={"kavenegar_enabled": True}))
    with TestClient(app, base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        response = client.post(
            f"/api/admin/events/{event_id}/message-previews",
            headers=write_headers(client),
            json={"items": [
                {"registration_id": ids[0], "kind": "bill", "channel": "sms"},
                {"registration_id": ids[1], "kind": "survey", "channel": "sms"},
            ]},
        )
        assert response.status_code == 201, response.text
        batch_id = response.json()["batch_id"]
        with factory() as session, session.begin():
            session.get(Registration, ids[1]).attendance = "absent_kept"
        response = _confirm(client, event_id, batch_id)
        assert response.status_code == 409
        assert response.json()["detail"] == "preview_stale"
    with factory() as session:
        assert session.get(EventMessageBatch, batch_id).status == "draft"
        assert session.scalar(select(func.count()).select_from(EventMessageDelivery)) == 0
