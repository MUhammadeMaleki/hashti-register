from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from test_management import management_environment  # noqa: F401

from app.core.database import build_session_factory
from app.models import (
    AuditLog,
    BotLink,
    BotOutbox,
    Event,
    EventCharge,
    EventSecretary,
    Guest,
    GuestAccount,
    Registration,
    User,
    Wallet,
)
from app.schemas.registrations import GroupBody, Member
from app.services.actor import bot_guest_context
from app.services.auth import Actor
from app.services.registrations import register_bot, register_one, register_public


def staff_link(user_id: int, platform_user_id: int, platform: str = "telegram") -> BotLink:
    return BotLink(
        platform=platform,
        platform_user_id=platform_user_id,
        platform_chat_id=platform_user_id + 1000,
        actor_type="user",
        user_id=user_id,
        linked_via="admin_token",
    )


def seed_recipients(session, event_id: int):
    super_admin = User(
        username="registration-super",
        full_name="مدیر کل",
        password_hash="hash",
        role="super_admin",
    )
    secretary = User(
        username="registration-secretary",
        full_name="دبیر",
        password_hash="hash",
        role="secretary",
    )
    inactive = User(
        username="registration-inactive",
        full_name="غیرفعال",
        password_hash="hash",
        role="super_admin",
        is_active=False,
    )
    outsider = User(
        username="registration-outsider",
        full_name="خارج از رویداد",
        password_hash="hash",
        role="secretary",
    )
    revoked = User(
        username="registration-revoked",
        full_name="قطع شده",
        password_hash="hash",
        role="secretary",
    )
    session.add_all([super_admin, secretary, inactive, outsider, revoked])
    session.flush()
    session.add_all(
        [
            EventSecretary(event_id=event_id, user_id=super_admin.id),
            EventSecretary(event_id=event_id, user_id=secretary.id),
            EventSecretary(event_id=event_id, user_id=inactive.id),
            EventSecretary(event_id=event_id, user_id=revoked.id),
            staff_link(super_admin.id, 7301),
            staff_link(secretary.id, 7302),
            staff_link(secretary.id, 7303, platform="bale"),
            staff_link(inactive.id, 7304),
            staff_link(outsider.id, 7305),
        ]
    )
    revoked_link = staff_link(revoked.id, 7306)
    revoked_link.revoked_at = datetime.now(UTC)
    session.add(revoked_link)
    session.flush()
    return super_admin, {7301, 7302, 7303}


@pytest.mark.parametrize("source", ["public", "telegram", "bale"])
def test_group_registration_outbox_source_partial_failure_and_retry(
    management_environment, source  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        event = Event(event_number=905, title="ثبت‌نام ربات", registration_status="open")
        existing = Guest(first_name="نام اصلی", last_name="حفظ‌شده", phone="09120000600")
        session.add_all([event, existing])
        session.flush()
        session.add(Wallet(guest_id=existing.id))
        session.flush()
        _, expected_platform_users = seed_recipients(session, event.id)
        event_id = event.id
        existing_id = existing.id

    body = GroupBody(
        members=[
            Member(first_name="نام جدید", last_name="نباید بنشیند", phone="09120000600"),
            Member(first_name="مخاطب", last_name="تازه", phone="۰۹۱۲۰۰۰۰۶۰۱"),
            Member(first_name="تکراری", last_name="خطا", phone="+989120000601"),
            Member(first_name="", last_name="نامعتبر", phone="09120000602"),
        ]
    )
    batch_id = f"bot:{source}:8101:registration-nonce"
    with factory() as session:
        response = register_public(session, event_id, body, source=source, batch_id=batch_id)
        assert [row["status"] for row in response["results"]] == [
            "created",
            "created",
            "error",
            "error",
        ]
        assert response["results"][2]["code"] == "already_registered"
        assert response["results"][3]["code"] == "invalid_registration"
        retry = register_public(session, event_id, body, source=source, batch_id=batch_id)
        assert all(row["status"] == "error" for row in retry["results"])

    with factory() as session:
        registrations = session.scalars(select(Registration)).all()
        assert len(registrations) == 2
        assert all(row.source == source for row in registrations)
        assert session.get(Guest, existing_id).first_name == "نام اصلی"
        assert session.scalar(select(func.count()).select_from(Guest)) == 2
        assert session.scalar(select(func.count()).select_from(Wallet)) == 2
        outboxes = session.scalars(select(BotOutbox).order_by(BotOutbox.id)).all()
        assert len(outboxes) == 3
        assert {
            row.payload_json["members"][0]["registration_id"] for row in outboxes
        } == {registrations[0].id}
        for outbox in outboxes:
            payload = outbox.payload_json
            assert outbox.event_type == "registration_created"
            assert outbox.status == "pending"
            assert outbox.ref_entity_type == "event"
            assert outbox.ref_entity_id == event_id
            assert outbox.dedup_key == f"reg_batch:{batch_id}:{outbox.bot_link_id}"
            assert payload["event_number"] == 905
            assert payload["event_title"] == "ثبت‌نام ربات"
            assert payload["source"] == source
            assert payload["successful_count"] == 2
            assert payload["active_count"] == 2
            assert len(payload["members"]) == 2
            assert payload["members"][0]["first_name"] == "نام اصلی"
            assert payload["members"][0]["is_new_guest"] is False
            assert payload["members"][1]["is_new_guest"] is True
            assert "09120000602" not in {member["phone"] for member in payload["members"]}
        linked_platform_users = set(
            session.scalars(
                select(BotLink.platform_user_id).where(
                    BotLink.id.in_([row.bot_link_id for row in outboxes])
                )
            )
        )
        assert linked_platform_users == expected_platform_users


def test_admin_registration_has_no_outbox(management_environment):  # noqa: F811
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        event = Event(event_number=906, title="ثبت‌نام دستی", registration_status="open")
        user = User(
            username="manual-registration-admin",
            full_name="مدیر",
            password_hash="hash",
            role="super_admin",
        )
        session.add_all([event, user])
        session.flush()
        session.add(staff_link(user.id, 7310))
        session.flush()
        event_id = event.id
        actor = Actor(type="user", id=user.id, session_id=1, role="super_admin")

    with factory() as session:
        registration_id = register_one(
            session,
            event_id,
            member=Member(first_name="دستی", last_name="پنل", phone="09120000603"),
            actor=actor,
            source="admin",
        )
        assert session.get(Registration, registration_id).source == "admin"
        assert session.scalar(select(func.count()).select_from(BotOutbox)) == 0


def test_outbox_failure_rolls_back_whole_registration_batch(
    management_environment, monkeypatch  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        event = Event(event_number=907, title="بازگشت کامل", registration_status="open")
        session.add(event)
        session.flush()
        event_id = event.id

    def fail_outbox(*args, **kwargs):
        raise RuntimeError("simulated outbox failure")

    monkeypatch.setattr("app.services.registrations.queue_registration_batch", fail_outbox)
    with factory() as session, pytest.raises(RuntimeError, match="simulated outbox failure"):
        register_public(
            session,
            event_id,
            GroupBody(
                members=[Member(first_name="برگشت", last_name="کامل", phone="09120000604")]
            ),
            source="telegram",
            batch_id="bot:telegram:8101:rollback",
        )

    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Guest)) == 0
        assert session.scalar(select(func.count()).select_from(Wallet)) == 0
        assert session.scalar(select(func.count()).select_from(Registration)) == 0
        assert session.scalar(select(func.count()).select_from(BotOutbox)) == 0


def test_linked_bot_group_registration_is_atomic_and_includes_self(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        event = Event(
            event_number=908,
            title="گروه اتمیک",
            registration_status="open",
            entry_fee=75_000,
        )
        self_guest = Guest(first_name="خود", last_name="کاربر", phone="09120000610")
        cancelled_guest = Guest(first_name="لغو", last_name="شده", phone="09120000612")
        session.add_all([event, self_guest, cancelled_guest])
        session.flush()
        session.add_all(
            [Wallet(guest_id=self_guest.id), Wallet(guest_id=cancelled_guest.id)]
        )
        link = BotLink(
            platform="telegram",
            platform_user_id=8101,
            platform_chat_id=8101,
            actor_type="guest",
            guest_id=self_guest.id,
            linked_via="share_contact",
        )
        session.add(link)
        session.flush()
        session.add(
            Registration(
                event_id=event.id,
                guest_id=cancelled_guest.id,
                status="cancelled",
                attendance="pending",
                source="public",
            )
        )
        event_id = event.id
        context = bot_guest_context(link)

    # The linked owner cannot be smuggled into the companions list a second time.
    with factory() as session, pytest.raises(Exception) as duplicate_exc:
        register_bot(
            session,
            event_id,
            [Member(first_name="خود", last_name="تکراری", phone="+989120000610")],
            context,
            source="telegram",
            batch_id="bot:telegram:8101:duplicate-self",
        )
    assert getattr(duplicate_exc.value, "detail", None) == {
        "code": "duplicate_member",
        "index": 0,
    }

    with factory() as session, pytest.raises(Exception) as exc_info:
        register_bot(
            session,
            event_id,
            [
                Member(first_name="همراه", last_name="جدید", phone="09120000611"),
                Member(first_name="لغو", last_name="شده", phone="09120000612"),
            ],
            context,
            source="telegram",
            batch_id="bot:telegram:8101:atomic-failure",
        )
    assert getattr(exc_info.value, "detail", None) == {
        "code": "registration_cancelled",
        "index": 1,
    }
    with factory() as session:
        assert session.scalar(
            select(func.count()).select_from(Registration).where(
                Registration.event_id == event_id, Registration.status == "active"
            )
        ) == 0
        assert session.scalar(select(Guest).where(Guest.phone == "09120000611")) is None
        assert session.scalar(select(func.count()).select_from(Guest)) == 2
        assert session.scalar(select(func.count()).select_from(Wallet)) == 2
        assert session.scalar(select(func.count()).select_from(EventCharge)) == 0
        assert session.scalar(select(func.count()).select_from(AuditLog)) == 0
        assert session.scalar(select(func.count()).select_from(BotOutbox)) == 0
        assert session.scalar(select(func.count()).select_from(GuestAccount)) == 0
        assert session.scalar(select(func.count()).select_from(BotLink)) == 1
