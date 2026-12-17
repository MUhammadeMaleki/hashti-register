"""Receipt approval settles only its owner's event, including before attendance."""

from datetime import date, timedelta

import pytest
from alembic.config import Config
from sqlalchemy import select, text
from test_management import management_environment  # noqa: F401
from test_payment_review import setup_admins

from alembic import command
from app.core.database import build_session_factory
from app.models import Event, Guest, PaymentSubmission, Registration, Wallet
from app.schemas.registrations import Member
from app.services.attendance import change_attendance
from app.services.auth import Actor
from app.services.cancellations import cancel_registration, reactivate_registration
from app.services.finance import registration_finance
from app.services.payment_review import review_payment
from app.services.registrations import register_one
from app.services.settlements import cancel_settlement_operation, settlement_operations


@pytest.mark.parametrize("amount", [50, 150, 300])
def test_receipt_before_attendance_and_cancellation(management_environment, amount):  # noqa: F811
    engine, _ = management_environment
    factory = build_session_factory(engine)
    boss, _ = setup_admins(engine)
    actor = Actor(type="user", id=boss, session_id=1, role="super_admin")
    with factory() as session, session.begin():
        event = Event(event_number=1, title="تست پرداخت", entry_fee=150,
                      registration_status="open")
        session.add(event)
        session.flush()
        event_id = event.id
    with factory() as session:
        registration_id = register_one(session, event_id, member=Member(
            first_name="تست", last_name="پرداخت", phone="09120004567"))
    with factory() as session, session.begin():
        registration = session.get(Registration, registration_id)
        assert registration.attendance == "pending"
        assert registration_finance(session, registration_id).debt == 150
        payment = PaymentSubmission(guest_id=registration.guest_id, event_id=event_id,
                                    amount=amount, tracking_code="test", idempotency_key="receipt")
        session.add(payment)
        session.flush()
        payment_id = payment.id
    with factory() as session:
        result = review_payment(session, payment_id=payment_id, approve=True,
                                reason=None, actor=actor, key="approve").body
    assert result["settled_amount"] == min(amount, 150)
    assert result["remaining_debt"] == max(150 - amount, 0)
    assert result["wallet_balance"] == max(amount - 150, 0)
    with factory() as session:
        assert review_payment(session, payment_id=payment_id, approve=True,
                              reason=None, actor=actor, key="approve").body == result
    with factory() as session:
        attendance = change_attendance(session, registration_id=registration_id,
                                       target="present", actor=actor, key="present")
    assert attendance.body["debt"] == max(150 - amount, 0)
    with factory() as session:
        operations = settlement_operations(session, registration_id)
    assert len(operations) == 1
    with factory() as session:
        cancel_settlement_operation(session, operation_id=operations[0]["id"],
                                    reason="تست", actor=actor, key="undo")
    with factory() as session:
        assert registration_finance(session, registration_id).debt == 150
        assert session.scalar(select(Wallet.balance)) == amount
    with factory() as session:
        cancel_registration(session, registration_id=registration_id, actor=actor, key="cancel")
    with factory() as session:
        result = reactivate_registration(session, registration_id=registration_id,
                                          actor=actor, key="reactivate").body
    assert result["debt"] == 150
    assert result["wallet_balance"] == amount


@pytest.mark.parametrize("cancelled,independent", [(True, False), (False, True), (False, False)])
def test_approval_does_not_spend_existing_credit(management_environment, cancelled, independent):  # noqa: F811
    engine, _ = management_environment
    factory = build_session_factory(engine)
    boss, _ = setup_admins(engine)
    actor = Actor(type="user", id=boss, session_id=1, role="super_admin")
    with factory() as session, session.begin():
        event = Event(event_number=1, title="تست", entry_fee=150, registration_status="open")
        session.add(event)
        session.flush()
        event_id = event.id
    with factory() as session:
        reg_id = register_one(session, event_id, member=Member(
            first_name="تست", last_name="کیف پول", phone="09120004568"))
    with factory() as session, session.begin():
        guest_id = session.get(Registration, reg_id).guest_id
        old = PaymentSubmission(guest_id=guest_id, amount=500, tracking_code="old",
                                idempotency_key="old")
        session.add(old)
        session.flush()
        old_id = old.id
    with factory() as session:
        review_payment(session, payment_id=old_id, approve=True, reason=None,
                       actor=actor, key="old")
    with factory() as session, session.begin():
        new = PaymentSubmission(guest_id=guest_id, event_id=None if independent else event_id,
                                amount=50, tracking_code="new", idempotency_key="new")
        session.add(new)
        session.flush()
        new_id = new.id
    if cancelled:
        with factory() as session:
            cancel_registration(session, registration_id=reg_id, actor=actor, key="cancel")
    with factory() as session:
        result = review_payment(session, payment_id=new_id, approve=True, reason=None,
                                actor=actor, key="new").body
    assert result["settled_amount"] == (0 if cancelled or independent else 50)
    assert result["wallet_balance"] == (550 if cancelled or independent else 500)


def test_backfill_only_untouched_upcoming_pending_registrations(management_environment):  # noqa: F811
    engine, _ = management_environment
    factory = build_session_factory(engine)
    config = Config("alembic.ini")
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "a4e8c2d610f9")
    with factory() as session, session.begin():
        guest = Guest(first_name="تست", last_name="مهاجرت", phone="09120004599")
        session.add(guest)
        session.flush()
        ids = []
        for index, kwargs in enumerate([
            {}, {"event_date": date.today() - timedelta(days=3)},
            {"is_cancelled": True}, {"is_historical_import": True},
        ]):
            event = Event(event_number=index + 1, title="مهاجرت", entry_fee=150, **kwargs)
            session.add(event)
            session.flush()
            reg_id = session.execute(
                text(
                    "INSERT INTO registrations (event_id, guest_id, source) "
                    "VALUES (:event_id, :guest_id, 'public') RETURNING id"
                ),
                {"event_id": event.id, "guest_id": guest.id},
            ).scalar_one()
            ids.append(reg_id)
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    with factory() as session:
        assert [registration_finance(session, rid).debt for rid in ids] == [150, 0, 0, 0]
