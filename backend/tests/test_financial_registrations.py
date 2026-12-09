"""Financial-table eligibility, totals, messages, and event access."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import event as sqlalchemy_event
from test_management import login, management_environment  # noqa: F401

from app.core.database import build_session_factory
from app.main import create_app
from app.models import (
    Event,
    EventCharge,
    EventDiscount,
    EventMessageBatch,
    EventMessageDelivery,
    EventSecretary,
    Guest,
    PaymentSubmission,
    Registration,
    User,
    Wallet,
    WalletTransaction,
)
from app.seed import bootstrap_admin
from app.services.finance import registration_finance
from app.services.financial_registrations import list_financial_registrations


def _read(session, event_id, filter_by="all", message_kind="bill", limit=50, offset=0):
    return list_financial_registrations(
        session,
        event_id=event_id,
        filter_by=filter_by,
        message_kind=message_kind,
        limit=limit,
        offset=offset,
    )


def test_financial_table_filters_before_pagination_and_matches_finance(db_session):
    suffix = uuid4().hex[:8]
    admin = User(
        username=f"bill02-{suffix}", full_name="مدیر", password_hash="hash", role="super_admin"
    )
    db_session.add(admin)
    db_session.flush()
    event_number = 100_000_000 + uuid4().int % 800_000_000
    current_event = Event(
        event_number=event_number,
        title="جدول مالی",
        survey_url="https://survey.example.test/new",
    )
    other_event = Event(event_number=event_number + 1, title="هشتی دیگر")
    db_session.add_all([current_event, other_event])
    db_session.flush()

    guests = [
        Guest(
            first_name="مهمان",
            last_name=str(index),
            phone=f"09{uuid4().int % 1_000_000_000:09d}",
        )
        for index in range(8)
    ]
    db_session.add_all(guests)
    db_session.flush()
    wallets = [Wallet(guest_id=guest.id, balance=150 if index == 0 else 0)
               for index, guest in enumerate(guests)]
    wallets[3].balance = 500
    db_session.add_all(wallets)
    db_session.flush()
    registrations = [
        Registration(
            event_id=current_event.id if index < 7 else other_event.id,
            guest_id=guest.id,
            source="admin",
            status="cancelled" if index == 5 else "active",
            attendance=[
                "present", "absent_forfeited", "present", "absent_kept",
                "pending", "present", "present", "present",
            ][index],
        )
        for index, guest in enumerate(guests)
    ]
    db_session.add_all(registrations)
    db_session.flush()
    for index, amount in [(0, 200), (1, 70), (6, 40), (7, 900)]:
        db_session.add(
            EventCharge(
                registration_id=registrations[index].id,
                type="entry",
                description="ورودی",
                amount=amount,
                created_by=admin.id,
            )
        )
    db_session.add(
        EventDiscount(
            registration_id=registrations[0].id,
            amount=30,
            reason="تخفیف آزمایشی",
            actor_id=admin.id,
            idempotency_key=f"bill02-discount-{suffix}",
        )
    )
    payment = PaymentSubmission(
        guest_id=guests[0].id,
        event_id=current_event.id,
        amount=200,
        tracking_code="BILL02",
        status="approved",
        reviewed_by=admin.id,
        reviewed_at=datetime.now(UTC),
        idempotency_key=f"bill02-payment-{suffix}",
    )
    excluded_payment = PaymentSubmission(
        guest_id=guests[3].id,
        event_id=current_event.id,
        amount=500,
        tracking_code="EXCLUDED",
        idempotency_key=f"bill02-excluded-{suffix}",
    )
    db_session.add_all([payment, excluded_payment])
    db_session.flush()
    db_session.add_all(
        [
            WalletTransaction(
                wallet_id=wallets[0].id,
                type="topup",
                amount=200,
                payment_submission_id=payment.id,
                actor_type="user",
                actor_id=admin.id,
                idempotency_key=f"bill02-topup-{suffix}",
            ),
            WalletTransaction(
                wallet_id=wallets[0].id,
                type="settlement",
                amount=-50,
                registration_id=registrations[0].id,
                actor_type="user",
                actor_id=admin.id,
                idempotency_key=f"bill02-settle-{suffix}",
            ),
        ]
    )
    batch = EventMessageBatch(
        event_id=current_event.id,
        created_by=admin.id,
        draft_json={},
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
    )
    db_session.add(batch)
    db_session.flush()
    db_session.add_all(
        [
            EventMessageDelivery(
                batch_id=batch.id,
                registration_id=registrations[0].id,
                guest_id=guests[0].id,
                kind="combined",
                channel="sms",
                destination_snapshot=guests[0].phone,
                body_text="پیام",
                finance_snapshot_json={"debt": 150},
                survey_url_snapshot="https://survey.example.test/old",
                status="sent",
            ),
            EventMessageDelivery(
                batch_id=batch.id,
                registration_id=registrations[1].id,
                guest_id=guests[1].id,
                kind="bill",
                channel="sms",
                destination_snapshot=guests[1].phone,
                body_text="پیام",
                finance_snapshot_json={"debt": 70},
                status="failed",
            ),
        ]
    )
    db_session.flush()

    sql_count = 0

    def count_query(_conn, _cursor, statement, _params, _context, _executemany):
        nonlocal sql_count
        if statement.lstrip().upper().startswith("SELECT"):
            sql_count += 1

    sqlalchemy_event.listen(db_session.bind, "before_cursor_execute", count_query)
    try:
        full = _read(db_session, current_event.id)
    finally:
        sqlalchemy_event.remove(db_session.bind, "before_cursor_execute", count_query)
    assert sql_count <= 6  # count, page, receipts, two message summaries, event
    assert full["total"] == 4
    assert [item["id"] for item in full["items"]] == [
        registrations[index].id for index in (0, 1, 2, 6)
    ]
    first = full["items"][0]
    assert (first["active_charge_total"], first["active_discounts"],
            first["active_settlements"], first["debt"], first["wallet_balance"]) == (
                200, 30, 50, 120, 150,
            )
    assert first["debt"] == registration_finance(db_session, registrations[0].id).debt
    assert [receipt["id"] for receipt in first["event_payments"]] == [payment.id]
    assert first["last_bill_message"]["value_changed"] is True
    assert first["last_survey_message"]["value_changed"] is True
    assert full["items"][1]["last_bill_message"]["status"] == "failed"
    assert full["items"][2]["debt"] == 0
    assert full["items"][2]["wallet_balance"] == 0

    page = _read(db_session, current_event.id, limit=1, offset=1)
    assert page["total"] == 4
    assert [item["id"] for item in page["items"]] == [registrations[1].id]
    assert _read(db_session, current_event.id, filter_by="debt")["total"] == 3
    assert [item["id"] for item in _read(
        db_session, current_event.id, filter_by="debt", limit=1, offset=2
    )["items"]] == [registrations[6].id]
    assert [item["id"] for item in _read(
        db_session, current_event.id, filter_by="unsent"
    )["items"]] == [registrations[6].id]
    assert [item["id"] for item in _read(
        db_session, current_event.id, filter_by="failed"
    )["items"]] == [registrations[1].id]
    assert [item["id"] for item in _read(
        db_session, current_event.id, filter_by="changed"
    )["items"]] == [registrations[0].id]
    assert [item["id"] for item in _read(
        db_session, current_event.id, filter_by="unsent", message_kind="survey"
    )["items"]] == [registrations[2].id, registrations[6].id]
    assert [item["id"] for item in _read(
        db_session, current_event.id, filter_by="changed", message_kind="survey"
    )["items"]] == [registrations[0].id]


def test_financial_endpoint_reuses_event_secretary_permission(management_environment):  # noqa: F811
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
        event_record = Event(event_number=1, title="هشتی")
        session.add_all([assigned, unrelated, event_record])
        session.flush()
        event_id = event_record.id
        session.add(EventSecretary(event_id=event_id, user_id=assigned.id))
    app = create_app(settings)
    with (
        TestClient(app, base_url="http://testserver") as admin_client,
        TestClient(app, base_url="http://testserver") as assigned_client,
        TestClient(app, base_url="http://testserver") as unrelated_client,
    ):
        login(admin_client, "boss", "boss-password-123")
        login(assigned_client, "assigned", "assigned-password-123")
        login(unrelated_client, "unrelated", "unrelated-password-123")
        url = f"/api/admin/events/{event_id}/financial-registrations"
        assert admin_client.get(url).status_code == 200
        assert assigned_client.get(url).json() == {
            "items": [], "total": 0, "limit": 50, "offset": 0,
        }
        assert unrelated_client.get(url).status_code == 403
        assert assigned_client.get(f"{url}?filter=invalid").status_code == 422
        assert assigned_client.get(
            "/api/admin/events/999999/financial-registrations"
        ).status_code == 404
