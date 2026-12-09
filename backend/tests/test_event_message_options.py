"""Survey-link authorization, validation and batched channel availability."""

from datetime import UTC, datetime

from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from test_management import login, management_environment, write_headers  # noqa: F401

from app.core.database import build_session_factory
from app.main import create_app
from app.models import BotLink, Event, EventCharge, EventSecretary, Guest, Registration, User
from app.seed import bootstrap_admin


def test_survey_link_and_message_options(management_environment):  # noqa: F811
    engine, settings = management_environment
    factory = build_session_factory(engine)
    with factory() as session:
        bootstrap_admin(session, username="boss", full_name="مدیر", password="boss-password-123")
    with factory() as session, session.begin():
        assigned = User(
            username="assigned", full_name="دبیر", role="secretary",
            password_hash=PasswordHasher().hash("assigned-password-123"),
        )
        unrelated = User(
            username="unrelated", full_name="دبیر دیگر", role="secretary",
            password_hash=PasswordHasher().hash("unrelated-password-123"),
        )
        event = Event(event_number=1, title="هشتی")
        other_event = Event(event_number=2, title="هشتی دیگر")
        session.add_all([assigned, unrelated, event, other_event])
        session.flush()
        event_id = event.id
        session.add(EventSecretary(event_id=event_id, user_id=assigned.id))
        guests = [
            Guest(first_name="مهمان", last_name=str(index), phone=f"0912345678{index}")
            for index in range(5)
        ]
        session.add_all(guests)
        session.flush()
        registrations = [
            Registration(
                event_id=event_id if index < 4 else other_event.id,
                guest_id=guest.id,
                status="active",
                attendance=[
                    "present", "absent_forfeited", "present", "absent_kept", "present"
                ][index],
                source="admin",
            )
            for index, guest in enumerate(guests)
        ]
        session.add_all(registrations)
        session.flush()
        ids = [registration.id for registration in registrations]
        session.add_all(
            [
                EventCharge(
                    registration_id=registrations[index].id,
                    type="entry", description="ورودی", amount=100, created_by=assigned.id,
                )
                for index in (0, 1, 3, 4)
            ]
        )
        session.add_all(
            [
                BotLink(
                    platform="telegram", platform_user_id=101, platform_chat_id=101,
                    actor_type="guest", guest_id=guests[0].id, linked_via="share_contact",
                ),
                BotLink(
                    platform="bale", platform_user_id=102, platform_chat_id=102,
                    actor_type="guest", guest_id=guests[0].id, linked_via="share_contact",
                    revoked_at=datetime.now(UTC),
                ),
                BotLink(
                    platform="bale", platform_user_id=103, platform_chat_id=103,
                    actor_type="guest", guest_id=guests[1].id, linked_via="share_contact",
                ),
            ]
        )

    enabled_settings = settings.model_copy(update={
        "telegram_bot_enabled": True, "bale_bot_enabled": False,
        "kavenegar_enabled": True,
    })
    app = create_app(enabled_settings)
    with (
        TestClient(app, base_url="http://testserver") as admin_client,
        TestClient(app, base_url="http://testserver") as assigned_client,
        TestClient(app, base_url="http://testserver") as unrelated_client,
    ):
        login(admin_client, "boss", "boss-password-123")
        login(assigned_client, "assigned", "assigned-password-123")
        login(unrelated_client, "unrelated", "unrelated-password-123")
        survey_url = f"/api/admin/events/{event_id}/survey-link"
        options_url = f"/api/admin/events/{event_id}/message-options"
        query = [("registration_ids", str(item)) for item in ids[:3]]
        assert unrelated_client.get(options_url, params=query).status_code == 403
        assert unrelated_client.get(survey_url).status_code == 403
        assert unrelated_client.patch(
            survey_url, json={"survey_url": "https://survey.example.org/form"},
            headers=write_headers(unrelated_client),
        ).status_code == 403
        assert assigned_client.patch(
            survey_url, json={"survey_url": "https://survey.example.org/form"},
        ).status_code == 403
        for invalid in (
            "http://survey.example.org/form", "https://user:pass@survey.example.org/form",
            "https://localhost/form", "https://127.0.0.1/form", "https://survey.example.org:bad/form",
        ):
            assert assigned_client.patch(
                survey_url, json={"survey_url": invalid},
                headers=write_headers(assigned_client),
            ).status_code == 422

        before = assigned_client.get(options_url, params=query)
        assert before.status_code == 200, before.text
        assert before.json()["survey_url"] is None
        assert all(not item["survey_available"] for item in before.json()["items"])
        assert assigned_client.patch(
            survey_url, json={"survey_url": "https://survey.example.org/form"},
            headers=write_headers(assigned_client),
        ).json() == {"survey_url": "https://survey.example.org/form"}
        assert assigned_client.get(survey_url).json() == {
            "survey_url": "https://survey.example.org/form",
        }
        response = assigned_client.get(options_url, params=query)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["survey_domain"] == "survey.example.org"
        first, second, third = body["items"]
        assert first == {
            "registration_id": ids[0], "bill_available": True, "survey_available": True,
            "channels": {"sms": True, "telegram": True, "bale": False},
        }
        assert second["bill_available"] is True
        assert second["survey_available"] is False
        assert second["channels"] == {"sms": True, "telegram": False, "bale": False}
        # The flexible composer allows staff to explicitly select a zero-debt guest.
        assert third["bill_available"] is True
        assert third["survey_available"] is True
        assert "platform_chat_id" not in response.text
        assert "api_key" not in response.text

        app.state.settings = enabled_settings.model_copy(update={
            "telegram_bot_enabled": False, "bale_bot_enabled": True,
            "kavenegar_enabled": False,
        })
        channels = assigned_client.get(options_url, params=query).json()["items"]
        assert channels[0]["channels"] == {
            "sms": False, "telegram": False, "bale": False,
        }
        assert channels[1]["channels"] == {
            "sms": False, "telegram": False, "bale": True,
        }
        for bad_id in (ids[3], ids[4], 999999):
            assert assigned_client.get(
                options_url, params={"registration_ids": bad_id}
            ).status_code == 404
        assert assigned_client.get(
            options_url, params=query + [("registration_ids", str(ids[0]))]
        ).status_code == 422
        assert assigned_client.patch(
            survey_url, json={"survey_url": None}, headers=write_headers(assigned_client),
        ).json() == {"survey_url": None}
        assert assigned_client.get(survey_url).json() == {"survey_url": None}
        assert all(not item["survey_available"] for item in
                   assigned_client.get(options_url, params=query).json()["items"])
