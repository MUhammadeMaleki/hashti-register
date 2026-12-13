"""New receipt entry points work identically on Telegram and Bale."""

import pytest
from sqlalchemy import select
from test_bot_registration_handlers import FlowRunner, RecordingPlatformClient, _find_cb
from test_bot_start_link_handlers import inline_callbacks
from test_management import management_environment  # noqa: F401

from app.core.database import build_session_factory
from app.models import BotLink, Event, Guest, PaymentSubmission, Registration, Wallet
from app.schemas.registrations import Member
from app.services.registrations import register_one


@pytest.mark.parametrize("platform", ["telegram", "bale"])
def test_independent_topup_and_direct_event_receipt(management_environment, platform):  # noqa: F811
    engine, _ = management_environment
    factory = build_session_factory(engine)
    client = RecordingPlatformClient(platform)
    bot = FlowRunner(factory, client, chat_id=90455, start_uid=1)
    with factory() as session, session.begin():
        event = Event(event_number=1, title="پرداخت", entry_fee=150, registration_status="open")
        session.add(event)
        session.flush()
        event_id = event.id
    with factory() as session:
        reg_id = register_one(session, event_id, member=Member(
            first_name="تست", last_name="ربات", phone="09120004577"))
    with factory() as session, session.begin():
        guest_id = session.get(Registration, reg_id).guest_id
        session.add(BotLink(platform=platform, platform_user_id=90455, platform_chat_id=90455,
                            actor_type="guest", guest_id=guest_id, linked_via="share_contact"))
    bot.cb("py:topup")
    assert "شارژ مستقل کیف پول" in client.messages[-1]["text"]
    bot.msg("۳۰۰")
    bot.msg("TEST-TOPUP")
    bot.cb(_find_cb(client.messages[-1], "py:ok:"))
    with factory() as session:
        receipt = session.scalar(select(PaymentSubmission))
        assert receipt.event_id is None and receipt.amount == 300
    bot.cb(f"st:event:{event_id}")
    assert f"py:receipt:{event_id}" in inline_callbacks(client.messages[-1])
    assert not any(cb.startswith("st:ok:") for cb in inline_callbacks(client.messages[-1]))
    bot.cb(f"py:receipt:{event_id}")
    bot.msg("۳۰۰")
    bot.msg("TEST-EVENT")
    final = _find_cb(client.messages[-1], "py:ok:")
    bot.cb(final)
    bot.cb(final)
    with factory() as session:
        receipts = session.scalars(select(PaymentSubmission).order_by(PaymentSubmission.id)).all()
        assert len(receipts) == 2
        assert receipts[1].event_id == event_id and receipts[1].guest_id == guest_id


def test_payment_continues_after_contact_link(management_environment):  # noqa: F811
    engine, _ = management_environment
    factory = build_session_factory(engine)
    client = RecordingPlatformClient("telegram")
    bot = FlowRunner(factory, client, chat_id=90456, start_uid=1)
    with factory() as session, session.begin():
        event = Event(event_number=1, title="اتصال", entry_fee=150, registration_status="open")
        session.add(event)
        session.flush()
        event_id = event.id
    with factory() as session:
        register_one(session, event_id, member=Member(
            first_name="تست", last_name="اتصال", phone="09120004578"))
    bot.cb(f"st:event:{event_id}")
    bot.cb("lk:menu")
    bot.cb("lk:contact")
    bot.contact("09120004578")
    assert f"st:event:{event_id}" in inline_callbacks(client.messages[-1])
    bot.cb(f"st:event:{event_id}")
    assert f"py:receipt:{event_id}" in inline_callbacks(client.messages[-1])


@pytest.mark.parametrize("group", [False, True])
def test_registration_is_complete_before_optional_payment(management_environment, group):  # noqa: F811
    engine, _ = management_environment
    factory = build_session_factory(engine)
    client = RecordingPlatformClient("telegram")
    bot = FlowRunner(factory, client, chat_id=90457, start_uid=1)
    with factory() as session, session.begin():
        event = Event(event_number=1, title="ثبت نام", entry_fee=150, registration_status="open")
        self_guest = Guest(first_name="نام", last_name="خانوادگی", phone="09120004580")
        session.add_all([event, self_guest])
        session.flush()
        session.add_all(
            [
                Wallet(guest_id=self_guest.id, balance=0),
                BotLink(
                    platform="telegram",
                    platform_user_id=90457,
                    platform_chat_id=90457,
                    actor_type="guest",
                    guest_id=self_guest.id,
                    linked_via="share_contact",
                ),
            ]
        )
        event_id = event.id
    bot.cb(f"rg:{'group' if group else 'single'}:{event_id}")
    if group:
        bot.msg("نام همراه")
        bot.msg("خانوادگی همراه")
        bot.msg("09120004581")
        bot.cb(_find_cb(client.messages[-1], "rg:sub:"))
    assert f"st:event:{event_id}" in inline_callbacks(client.messages[-1])
    assert "بعداً" in client.messages[-1]["text"]
    if group:
        assert "انتقال سهم همراهان" in client.messages[-1]["text"]
    with factory() as session:
        regs = session.scalars(select(Registration)).all()
        assert len(regs) == (2 if group else 1)
        assert all(reg.status == "active" and reg.attendance == "pending" for reg in regs)
        assert session.scalar(select(PaymentSubmission)) is None
