import pytest

from app.models import (
    BotLink,
    Event,
    EventCharge,
    Guest,
    GuestAccount,
    Registration,
    User,
    Wallet,
)
from app.services.actor import bot_guest_context, web_guest_context
from app.services.finance import append_transaction
from app.services.guest_portal import (
    my_finance,
    my_profile,
    my_registrations,
    my_transactions,
    my_wallet,
)


def test_guest_actor_context_preserves_web_and_bot_identities(db_session):
    guest = Guest(first_name="مهمان", last_name="زمینه", phone="09120000301")
    db_session.add(guest)
    db_session.flush()
    account = GuestAccount(guest_id=guest.id, phone=guest.phone, password_hash="hash")
    link = BotLink(
        platform="telegram",
        platform_user_id=7001,
        platform_chat_id=8001,
        actor_type="guest",
        guest_id=guest.id,
        linked_via="share_contact",
    )
    db_session.add_all([account, link])
    db_session.flush()

    web = web_guest_context(account)
    assert web.owner_guest_id == guest.id
    assert web.actor_type == "guest"
    assert web.actor_id == account.id
    assert web.guest_account_id == account.id
    assert web.channel == "web"
    assert web.audit_metadata() == {"channel": "web"}

    bot = bot_guest_context(link)
    assert bot.owner_guest_id == guest.id
    assert bot.actor_type == "bot_guest"
    assert bot.actor_id == guest.id
    assert bot.guest_account_id is None
    assert bot.bot_link_id == link.id
    assert bot.platform_user_id == 7001
    assert bot.channel == "telegram"
    assert bot.audit_metadata() == {
        "channel": "telegram",
        "bot_link_id": link.id,
        "platform_user_id": 7001,
    }

    link.actor_type = "user"
    with pytest.raises(ValueError, match="invalid_guest_bot_link"):
        bot_guest_context(link)


def test_bot_guest_reads_only_owned_portal_data_without_web_account(db_session):
    owner = Guest(first_name="مالک", last_name="ربات", phone="09120000302")
    other = Guest(first_name="مهمان", last_name="دیگر", phone="09120000303")
    user = User(
        username="portal-bot-admin", full_name="مدیر", password_hash="hash", role="super_admin"
    )
    db_session.add_all([owner, other, user])
    db_session.flush()
    owner_wallet = Wallet(guest_id=owner.id)
    other_wallet = Wallet(guest_id=other.id)
    db_session.add_all([owner_wallet, other_wallet])
    db_session.flush()
    event = Event(event_number=902, title="رویداد مالک", entry_fee=0)
    other_event = Event(event_number=903, title="رویداد دیگر", entry_fee=0)
    db_session.add_all([event, other_event])
    db_session.flush()
    registration = Registration(event_id=event.id, guest_id=owner.id, source="telegram")
    other_registration = Registration(
        event_id=other_event.id, guest_id=other.id, source="telegram"
    )
    db_session.add_all([registration, other_registration])
    db_session.flush()
    db_session.add(
        EventCharge(
            registration_id=registration.id,
            type="entry",
            description="ورودی",
            amount=300,
            created_by=user.id,
        )
    )
    append_transaction(
        db_session,
        wallet=owner_wallet,
        type="manual_adjust",
        amount=500,
        actor_type="bot_guest",
        actor_id=owner.id,
        key="bot-portal-credit",
        note="اعتبار ربات",
    )
    append_transaction(
        db_session,
        wallet=other_wallet,
        type="manual_adjust",
        amount=900,
        actor_type="user",
        actor_id=user.id,
        key="other-portal-credit",
        note="اعتبار دیگر",
    )
    db_session.flush()

    assert my_profile(db_session, owner.id)["phone"] == owner.phone
    registrations = my_registrations(db_session, owner.id)
    assert [row["id"] for row in registrations] == [registration.id]
    assert registrations[0]["debt"] == 300
    wallet = my_wallet(db_session, owner.id)
    assert wallet["balance"] == 500
    assert wallet["event_debts"][0]["registration_id"] == registration.id
    transactions = my_transactions(db_session, owner.id)
    assert [(row["amount"], row["note"]) for row in transactions] == [(500, "اعتبار ربات")]
    finance = my_finance(db_session, owner.id)
    assert finance["wallet_balance"] == 500
    assert [row["id"] for row in finance["registrations"]] == [registration.id]
    assert [row["amount"] for row in finance["transactions"]] == [500]
