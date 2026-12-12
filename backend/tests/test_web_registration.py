"""Authenticated web registrations do not trust browser-supplied identity."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_management import HEADERS, ORIGIN, management_environment, write_headers  # noqa: F401

from app.core.database import build_session_factory
from app.main import create_app
from app.models import (
    Event,
    EventCharge,
    Guest,
    GuestAccount,
    Registration,
    Wallet,
    WebRegistrationBatch,
)
from app.schemas.registrations import WebRegistrationBody
from app.services.actor import web_guest_context
from app.services.auth import register_guest
from app.services.registrations import register_web


def test_web_registration_identity_nonbinding_capacity_and_replay(management_environment):  # noqa: F811
    engine, settings = management_environment
    factory = build_session_factory(engine)
    with factory() as session:
        own_id, _ = register_guest(
            session,
            first_name="محمد",
            last_name="تستی",
            phone="09120000300",
            password="guest-password-123",
            settings=settings,
        )
    with factory() as session, session.begin():
        event = Event(
            event_number=300,
            title="هشتی آزمایشی",
            registration_status="open",
            capacity=2,
            entry_fee=100,
        )
        session.add(event)
        session.flush()
        event_id = event.id
    path = f"/api/public/events/{event_id}/register"
    request_id = str(uuid4())
    body = {
        "request_id": request_id,
        "companions": [
            {"first_name": "همراه", "last_name": "تستی", "phone": "09120000301"},
        ],
    }
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        assert client.post(path, headers=HEADERS, json=body).status_code == 403
        assert (
            client.post(path, headers={**HEADERS, "X-CSRF-Token": "wrong"}, json=body).status_code
            == 403
        )
        assert (
            client.post(
                "/api/auth/guest/login",
                headers=HEADERS,
                json={
                    "phone": "09120000300",
                    "password": "guest-password-123",
                },
            ).status_code
            == 200
        )
        headers = write_headers(client)
        assert (
            client.post(
                path, headers=headers, json={"request_id": request_id, "members": []}
            ).status_code
            == 422
        )
        assert (
            client.post(
                path,
                headers=headers,
                json={
                    "request_id": request_id,
                    "companions": [{"first_name": "الف", "last_name": "ب", "phone": "09120000300"}],
                },
            ).json()["detail"]["code"]
            == "duplicate_member"
        )
        response = client.post(path, headers=headers, json=body)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["self"]["status"] == "created"
        assert result["companions"][0]["status"] == "created"
        assert client.post(path, headers=headers, json=body).json() == result
        changed = {**body, "companions": []}
        assert (
            client.post(path, headers=headers, json=changed).json()["detail"] == "request_id_reused"
        )
        new_request = {**changed, "request_id": str(uuid4())}
        again = client.post(path, headers=headers, json=new_request)
        assert again.status_code == 200
        assert again.json()["self"]["status"] == "already_registered"
        above_capacity = {
            "request_id": str(uuid4()),
            "companions": [
                {"first_name": "جدید", "last_name": "تستی", "phone": "09120000302"},
            ],
        }
        extra = client.post(path, headers=headers, json=above_capacity)
        assert extra.status_code == 200, extra.text
        assert extra.json()["self"]["status"] == "already_registered"
        assert extra.json()["companions"][0]["status"] == "created"
        duplicate = {
            "request_id": str(uuid4()),
            "companions": [
                {"first_name": "الف", "last_name": "تستی", "phone": "09120000301"},
                {"first_name": "ب", "last_name": "تستی", "phone": "+989120000301"},
            ],
        }
        assert (
            client.post(path, headers=headers, json=duplicate).json()["detail"]["code"]
            == "duplicate_member"
        )
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Registration)) == 3
        assert session.scalar(select(func.count()).select_from(EventCharge)) == 3
        assert session.scalar(select(func.count()).select_from(WebRegistrationBatch)) == 3
        assert session.scalar(select(func.count()).select_from(GuestAccount)) == 1
        assert session.get(Guest, own_id).phone == "09120000300"
        assert session.scalar(select(Wallet.balance).where(Wallet.guest_id == own_id)) == 0


def test_web_registration_concurrent_retry_creates_one_charge(management_environment):  # noqa: F811
    engine, settings = management_environment
    factory = build_session_factory(engine)
    with factory() as session:
        guest_id, account_id = register_guest(
            session,
            first_name="همزمان",
            last_name="آزمایش",
            phone="09120000310",
            password="guest-password-123",
            settings=settings,
        )
    with factory() as session, session.begin():
        event = Event(
            event_number=310,
            title="هشتی همزمان",
            registration_status="open",
            capacity=1,
            entry_fee=200,
        )
        session.add(event)
        session.flush()
        event_id = event.id
    request = WebRegistrationBody(request_id=uuid4(), companions=[])

    def submit():
        with factory() as session:
            account = session.get(GuestAccount, account_id)
            context = web_guest_context(account)
            return register_web(session, event_id, request, context)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(lambda _: submit(), range(2)))
    assert first == second
    assert first["self"]["status"] == "created"
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Registration)) == 1
        assert session.scalar(select(func.count()).select_from(EventCharge)) == 1
        assert session.scalar(select(func.count()).select_from(WebRegistrationBatch)) == 1
        assert session.get(Guest, guest_id).phone == "09120000310"


def test_web_registration_same_new_companion_across_events_reuses_profile(
    management_environment,  # noqa: F811
):
    engine, settings = management_environment
    factory = build_session_factory(engine)
    with factory() as session:
        _, account_id = register_guest(
            session,
            first_name="ثبت‌کننده",
            last_name="همزمان",
            phone="09120000320",
            password="guest-password-123",
            settings=settings,
        )
    with factory() as session, session.begin():
        events = [
            Event(event_number=320 + index, title=f"هشتی {index}", registration_status="open")
            for index in range(2)
        ]
        session.add_all(events)
        session.flush()
        event_ids = [event.id for event in events]

    def submit(event_id: int) -> dict:
        with factory() as session:
            account = session.get(GuestAccount, account_id)
            return register_web(
                session,
                event_id,
                WebRegistrationBody(
                    request_id=uuid4(),
                    companions=[
                        {"first_name": "همراه", "last_name": "مشترک", "phone": "09120000321"}
                    ],
                ),
                web_guest_context(account),
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(submit, event_ids))
    assert all(row["companions"][0]["status"] == "created" for row in responses)
    with factory() as session:
        companion_ids = set(session.scalars(select(Guest.id).where(Guest.phone == "09120000321")))
        assert len(companion_ids) == 1
        assert session.scalar(select(func.count()).select_from(Registration)) == 4
