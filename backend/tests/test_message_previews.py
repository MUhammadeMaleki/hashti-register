"""Per-recipient draft previews are personal, bounded and side-effect free."""

from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select
from test_management import login, management_environment, write_headers  # noqa: F401

from app.core.database import build_session_factory
from app.main import create_app
from app.models import (
    BotLink,
    Event,
    EventCharge,
    EventDiscount,
    EventMessageBatch,
    EventMessageDelivery,
    EventSecretary,
    Guest,
    Registration,
    User,
    Wallet,
    WalletTransaction,
)
from app.schemas.event_messages import MessagePreviewRequest
from app.seed import bootstrap_admin
from app.services.event_messages import SHARED_MESSAGE_TEMPLATES, _check_draft


def _seed(factory):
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
        event = Event(
            event_number=12, title="هشتی گفت‌وگو",
            survey_url="https://survey.example.org/form",
        )
        other_event = Event(event_number=13, title="هشتی دیگر")
        session.add_all([assigned, unrelated, event, other_event])
        session.flush()
        event_id = event.id
        session.add(EventSecretary(event_id=event_id, user_id=assigned.id))
        guests = [
            Guest(first_name="هشتی‌نشین", last_name=f"نفر{index}", phone=f"0912345678{index}")
            for index in range(5)
        ]
        session.add_all(guests)
        session.flush()
        wallets = [Wallet(guest_id=guest.id, balance=170 if index == 0 else 0)
                   for index, guest in enumerate(guests)]
        session.add_all(wallets)
        registrations = [
            Registration(
                event_id=event_id if index < 4 else other_event.id,
                guest_id=guest.id,
                status="active",
                attendance=[
                    "present", "present", "present", "absent_kept", "present"
                ][index],
                source="admin",
            )
            for index, guest in enumerate(guests)
        ]
        session.add_all(registrations)
        session.flush()
        session.add_all([
            EventCharge(
                registration_id=registrations[index].id,
                type="order", description="جزئیات محرمانهٔ سفارش", amount=amount,
                created_by=assigned.id,
            )
            for index, amount in ((0, 200), (2, 150), (3, 70), (4, 90))
        ])
        session.add(EventDiscount(
            registration_id=registrations[0].id,
            amount=50, reason="تخفیف", actor_id=assigned.id,
            idempotency_key="bill05-discount",
        ))
        session.add(WalletTransaction(
            wallet_id=wallets[0].id, type="settlement", amount=-30,
            registration_id=registrations[0].id, actor_type="user", actor_id=assigned.id,
            idempotency_key="bill05-settlement",
        ))
        session.add(BotLink(
            platform="telegram", platform_user_id=987654321, platform_chat_id=987654321,
            actor_type="guest", guest_id=guests[2].id, linked_via="share_contact",
        ))
        ids = [registration.id for registration in registrations]
    return event_id, ids


def test_message_preview_personalizes_three_kinds_without_sending(management_environment):  # noqa: F811
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    enabled_settings = settings.model_copy(update={
        "kavenegar_enabled": True, "telegram_bot_enabled": True,
    })
    app = create_app(enabled_settings)
    with TestClient(app, base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        url = f"/api/admin/events/{event_id}/message-previews"
        assert client.get(f"/api/admin/events/{event_id}/message-templates").status_code == 200
        response = client.post(url, headers=write_headers(client), json={
            "items": [
                {"registration_id": ids[0], "channel": "sms", "kind": "bill"},
                {"registration_id": ids[1], "channel": "sms", "kind": "survey"},
                {"registration_id": ids[2], "channel": "telegram", "kind": "combined"},
            ],
            "templates": {
                "bill": {"introduction": "لطفاً حساب این هشتی را ببینید."},
                "survey": {"introduction": "نظرت را برایمان بنویس."},
                "combined": {"introduction": "هم حساب را ببین و هم نظرت را بگو."},
            },
        })
        assert response.status_code == 201, response.text
        result = response.json()
        assert result["channel_counts"] == {"sms": 2, "telegram": 1, "bale": 0}
        assert len(result["items"]) == 3
        bill, survey, combined = result["items"]
        assert bill["finance"] == {
            "charges": 200, "discounts": 50, "settlements": 30, "debt": 120,
        }
        assert "۱۲۰ تومان" in bill["body_text"]
        assert "هشتی شماره ۱۲" in bill["body_text"]
        assert f"{settings.public_origin}/events/{event_id}?payment=1" in bill["body_text"]
        assert "جزئیات محرمانهٔ سفارش" not in bill["body_text"]
        assert "جمع هزینه" not in bill["body_text"]  # SMS is concise
        assert bill["sms_multipart_warning"] is True
        assert survey["finance"] is None
        assert "https://survey.example.org/form" in survey["body_text"]
        assert "بدهی" not in survey["body_text"]
        assert "تومان" not in survey["body_text"]
        assert "پرداخت" not in survey["body_text"]
        assert combined["finance"]["debt"] == 150
        assert "۱۵۰ تومان" in combined["body_text"]
        assert "جمع هزینه" in combined["body_text"]
        assert "لینک نظرسنجی" in combined["body_text"]
        assert "987654321" not in response.text
        assert "جزئیات محرمانهٔ سفارش" not in response.text

    with factory() as session:
        batch = session.get(EventMessageBatch, result["batch_id"])
        assert batch.status == "draft"
        assert batch.event_id == event_id
        assert batch.created_by > 0
        assert 590 <= (batch.expires_at - batch.created_at).total_seconds() <= 610
        assert len(batch.draft_json["items"]) == 3
        assert batch.draft_json["items"][2]["destination_snapshot"] == "987654321"
        assert batch.draft_json["items"][0]["body_text"] == bill["body_text"]
        assert batch.draft_json["items"][1]["finance_snapshot_json"] is None
        assert session.scalar(select(func.count()).select_from(EventMessageDelivery)) == 0
        assert session.scalar(
            select(Wallet.balance).join(Guest, Wallet.guest_id == Guest.id)
            .where(Guest.phone == "09123456780")
        ) == 170
        assert session.scalar(select(func.count()).select_from(WalletTransaction)) == 1


def test_shared_template_personalizes_recipients_and_preserves_facts(management_environment):  # noqa: F811
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    enabled = settings.model_copy(update={"kavenegar_enabled": True})
    url = f"/api/admin/events/{event_id}/message-previews"
    selections = [
        {"registration_id": registration_id, "channel": "sms", "kind": "bill"}
        for registration_id in (ids[0], ids[2])
    ]
    with TestClient(create_app(enabled), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        headers = write_headers(client)
        defaults = client.get(f"/api/admin/events/{event_id}/message-templates")
        template = defaults.json()["shared"]["bill"]
        edited = template.replace("صورتحساب", "گزارش مالی")
        updated = client.post(url, headers=headers, json={
            "items": selections, "template_text": edited,
        })
        assert updated.status_code == 201, updated.text
        first, second = updated.json()["items"]
        assert "گزارش مالی" in first["body_text"]
        assert "گزارش مالی" in second["body_text"]
        assert "۱۲۰ تومان" in first["body_text"]
        assert "۱۵۰ تومان" in second["body_text"]
        assert first["body_text"] != second["body_text"]
        confirmed = client.post(
            f"/api/admin/events/{event_id}/message-batches/{updated.json()['batch_id']}/confirm",
            headers=headers,
        )
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["deliveries"][0]["body_text"] == first["body_text"]

        for bad in (
            edited.replace("{بدهی}", ""),
            edited.replace("{لینک_پرداخت}", "https://elsewhere.example.org"),
            edited + "\nبرای نفر دیگر ۲۰۰ تومان",
        ):
            response = client.post(url, headers=headers, json={
                "items": selections, "template_text": bad,
            })
            assert response.status_code == 422, response.text

        survey_template = defaults.json()["shared"]["survey"]
        survey = client.post(url, headers=headers, json={
            "items": [{"registration_id": ids[1], "channel": "sms", "kind": "survey"}],
            "template_text": survey_template,
        })
        assert survey.status_code == 201, survey.text
        assert "بدهی" not in survey.json()["items"][0]["body_text"]
        assert client.post(url, headers=headers, json={
            "items": [{"registration_id": ids[1], "channel": "sms", "kind": "survey"}],
            "template_text": survey_template + "\nبدهی را بپردازید.",
        }).status_code == 422
        assert client.post(url, headers=headers, json={
            "items": [selections[0], {
                "registration_id": ids[1], "channel": "sms", "kind": "survey",
            }],
            "template_text": template,
        }).status_code == 422


def test_preview_rejects_bad_selection_permissions_and_unavailable_channel(
    management_environment,  # noqa: F811
):
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    enabled_settings = settings.model_copy(update={
        "kavenegar_enabled": True, "telegram_bot_enabled": False,
    })
    app = create_app(enabled_settings)
    url = f"/api/admin/events/{event_id}/message-previews"
    with (
        TestClient(app, base_url="http://testserver") as assigned_client,
        TestClient(app, base_url="http://testserver") as unrelated_client,
    ):
        login(assigned_client, "assigned", "assigned-password-123")
        login(unrelated_client, "unrelated", "unrelated-password-123")
        valid = {"items": [{
            "registration_id": ids[0], "kind": "bill", "channel": "sms",
        }]}
        assert unrelated_client.post(
            url, json=valid, headers=write_headers(unrelated_client)
        ).status_code == 403
        assert unrelated_client.get(
            f"/api/admin/events/{event_id}/message-templates"
        ).status_code == 403
        assert assigned_client.post(url, json=valid).status_code == 403
        for item, status, detail in [
            ({"registration_id": ids[3], "kind": "bill", "channel": "sms"},
             404, "registration_not_found"),
            ({"registration_id": ids[4], "kind": "bill", "channel": "sms"},
             404, "registration_not_found"),
            ({"registration_id": ids[2], "kind": "combined", "channel": "telegram"},
             422, "channel_unavailable"),
        ]:
            response = assigned_client.post(
                url, json={"items": [item]}, headers=write_headers(assigned_client),
            )
            assert (response.status_code, response.json().get("detail")) == (
                status, detail,
            ), response.text
        duplicate = {"items": [valid["items"][0], valid["items"][0]]}
        assert assigned_client.post(
            url, json=duplicate, headers=write_headers(assigned_client)
        ).status_code == 422
        assert assigned_client.post(
            url, json={"items": valid["items"] * 51},
            headers=write_headers(assigned_client),
        ).status_code == 422
        with factory() as session, session.begin():
            session.get(Event, event_id).survey_url = None
        response = assigned_client.post(
            url, json={"items": [{
                "registration_id": ids[1], "kind": "survey", "channel": "sms",
            }]}, headers=write_headers(assigned_client),
        )
        assert (response.status_code, response.json()["detail"]) == (
            422, "message_kind_unavailable",
        )
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(EventMessageBatch)) == 0


def test_editable_messages_allow_zero_debt_links_and_multiple_channels(management_environment):  # noqa: F811
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    enabled_settings = settings.model_copy(update={
        "kavenegar_enabled": True, "telegram_bot_enabled": True,
    })
    app = create_app(enabled_settings)
    with TestClient(app, base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        url = f"/api/admin/events/{event_id}/message-previews"
        response = client.post(url, headers=write_headers(client), json={
            "items": [
                {"registration_id": ids[1], "kind": "bill", "channel": "sms"},
                {"registration_id": ids[2], "kind": "bill", "channel": "sms"},
                {"registration_id": ids[2], "kind": "bill", "channel": "telegram"},
            ],
            "editable_text": "سلام {نام}، بدهی {بدهی} تومان. https://survey.example.org/form",
        })
        assert response.status_code == 201, response.text
        preview = response.json()
        assert preview["channel_counts"] == {"sms": 2, "telegram": 1, "bale": 0}
        assert "۰ تومان" in preview["items"][0]["body_text"]
        assert all("https://survey.example.org/form" in item["body_text"]
                   for item in preview["items"])
        confirm = client.post(
            f"/api/admin/events/{event_id}/message-batches/{preview['batch_id']}/confirm",
            headers=write_headers(client),
        )
        assert confirm.status_code == 200, confirm.text
        assert len(confirm.json()["deliveries"]) == 3
        with factory() as session:
            batch = session.get(EventMessageBatch, preview["batch_id"])
            event = session.get(Event, event_id)
            assert len(_check_draft(
                session, batch=batch, event=event, settings=enabled_settings,
                only_registration_id=ids[2], only_channel="telegram",
            )) == 1

        free = client.post(url, headers=write_headers(client), json={
            "items": [{"registration_id": ids[1], "kind": "custom", "channel": "sms"}],
            "editable_text": "سلام {نام}، این لینک را ببین: https://survey.example.org/form",
        })
        assert free.status_code == 201, free.text
        assert free.json()["items"][0]["finance"] is None
        assert free.json()["items"][0]["survey_url"] is None
        confirmed_free = client.post(
            f"/api/admin/events/{event_id}/message-batches/{free.json()['batch_id']}/confirm",
            headers=write_headers(client),
        )
        assert confirmed_free.status_code == 200, confirmed_free.text
        finance_page = client.get(f"/api/admin/events/{event_id}/financial-registrations")
        assert finance_page.status_code == 200
        by_id = {item["id"]: item for item in finance_page.json()["items"]}
        assert by_id[ids[1]]["last_message"]["kind"] == "custom"

        invalid = client.post(url, headers=write_headers(client), json={
            "items": [{"registration_id": ids[1], "kind": "custom", "channel": "sms"}],
            "editable_text": "سلام {شماره_کارت}",
        })
        assert invalid.status_code == 422
        assert invalid.json()["detail"] == "message_template_tokens_invalid"


def test_default_bill_highlights_quoted_event_name_only_for_bots(management_environment):  # noqa: F811
    engine, settings = management_environment
    factory = build_session_factory(engine)
    event_id, ids = _seed(factory)
    enabled = settings.model_copy(update={
        "kavenegar_enabled": True, "telegram_bot_enabled": True,
    })
    with TestClient(create_app(enabled), base_url="http://testserver") as client:
        login(client, "assigned", "assigned-password-123")
        response = client.post(
            f"/api/admin/events/{event_id}/message-previews",
            headers=write_headers(client),
            json={
                "items": [
                    {"registration_id": ids[2], "kind": "bill", "channel": "sms"},
                    {"registration_id": ids[2], "kind": "bill", "channel": "telegram"},
                ],
                "editable_text": SHARED_MESSAGE_TEMPLATES["bill"],
            },
        )
        assert response.status_code == 201, response.text
        by_channel = {item["channel"]: item["body_text"] for item in response.json()["items"]}
        assert "**«هشتی" in by_channel["telegram"]
        assert "**" not in by_channel["sms"]
        assert "«هشتی" in by_channel["sms"]


def test_editable_text_cannot_override_recipient_facts():
    valid = {"items": [{"registration_id": 1, "channel": "sms", "kind": "bill"}]}
    for bad_text in (
        "برای نفر دیگر ۲۰۰ تومان", "https://elsewhere.example.org", "www.example.org",
        "{debt}", "example.org", "other@example.org",
    ):
        try:
            MessagePreviewRequest.model_validate({
                **valid, "templates": {"bill": {"introduction": bad_text}},
            })
        except ValidationError:
            pass
        else:
            raise AssertionError(f"Accepted unsafe custom text: {bad_text}")
    try:
        MessagePreviewRequest.model_validate({
            **valid, "templates": {"survey": {"closing": "بدهی خود را پرداخت کنید"}},
        })
    except ValidationError:
        pass
    else:
        raise AssertionError("Accepted financial claim in survey-only template")
