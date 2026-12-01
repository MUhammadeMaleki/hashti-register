import hashlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_financial_races import race, setup
from test_management import ORIGIN, management_environment, write_headers  # noqa: F401
from test_payments import guest

from app.main import create_app
from app.models import (
    AuditLog,
    BotLink,
    Guest,
    GuestAccount,
    IdempotencyRequest,
    Wallet,
    WalletTransaction,
)
from app.services.actor import bot_guest_context
from app.services.finance import FinanceError, registration_finance
from app.services.settlements import settle_registration


def make_bot_actor(factory, guest_id: int, platform_user_id: int = 7201):
    with factory() as session, session.begin():
        link = BotLink(
            platform="telegram",
            platform_user_id=platform_user_id,
            platform_chat_id=platform_user_id + 1000,
            actor_type="guest",
            guest_id=guest_id,
            linked_via="share_contact",
        )
        session.add(link)
        session.flush()
        return bot_guest_context(link)


def test_bot_guest_settles_replays_and_cannot_spend_another_guests_registration(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory, _, (guest_id, wallet_id, registration_id, _) = setup(engine)
    actor = make_bot_actor(factory, guest_id)
    key = "bot:telegram:settle:registration:nonce"
    with factory() as session:
        settled = settle_registration(
            session, registration_id=registration_id, amount=80, actor=actor, key=key
        ).body
        assert settled["debt"] == 20
        assert settled["wallet_balance"] == 20
        replay = settle_registration(
            session, registration_id=registration_id, amount=80, actor=actor, key=key
        ).body
        assert replay == settled

    with factory() as session, session.begin():
        other = Guest(first_name="مهمان", last_name="دیگر", phone="09120000501")
        session.add(other)
        session.flush()
        other_id = other.id
    other_actor = make_bot_actor(factory, other_id, platform_user_id=7202)
    with factory() as session, pytest.raises(FinanceError) as denied:
        settle_registration(
            session,
            registration_id=registration_id,
            amount=10,
            actor=other_actor,
            key="bot:telegram:settle:foreign",
        )
    assert denied.value.code == "registration_not_found"
    assert denied.value.status == 404

    with factory() as session:
        transaction = session.scalar(
            select(WalletTransaction).where(WalletTransaction.type == "settlement")
        )
        assert transaction.actor_type == "bot_guest"
        assert transaction.actor_id == guest_id
        assert transaction.idempotency_key == "settlement:" + hashlib.sha256(
            f"bot_guest:{guest_id}:{key}".encode()
        ).hexdigest()
        assert session.get(Wallet, wallet_id).balance == 20
        assert registration_finance(session, registration_id).debt == 20
        request = session.scalar(
            select(IdempotencyRequest).where(IdempotencyRequest.operation == "registration.settle")
        )
        assert request.actor_type == "bot_guest"
        assert request.actor_id == guest_id
        audit = session.scalar(select(AuditLog).where(AuditLog.action == "registration.settled"))
        assert audit.actor_type == "bot_guest"
        assert audit.actor_id == guest_id
        assert audit.metadata_json["channel"] == "telegram"
        assert audit.metadata_json["bot_link_id"] == actor.bot_link_id
        assert audit.metadata_json["platform_user_id"] == 7201
        assert session.scalar(select(func.count()).select_from(GuestAccount)) == 0


def test_bot_guest_concurrent_settlements_spend_wallet_once(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory, _, (guest_id, wallet_id, registration_id, _) = setup(engine)
    actor = make_bot_actor(factory, guest_id)
    first = lambda session: settle_registration(  # noqa: E731
        session,
        registration_id=registration_id,
        amount=80,
        actor=actor,
        key="bot:telegram:settle:first",
    ).body
    second = lambda session: settle_registration(  # noqa: E731
        session,
        registration_id=registration_id,
        amount=80,
        actor=actor,
        key="bot:telegram:settle:second",
    ).body

    outcomes = race(factory, first, second)
    assert sum(isinstance(outcome, dict) for outcome in outcomes) == 1
    assert sum(
        isinstance(outcome, str)
        and outcome in {"insufficient_balance", "settlement_exceeds_debt"}
        for outcome in outcomes
    ) == 1
    with factory() as session:
        assert session.get(Wallet, wallet_id).balance == 20
        assert registration_finance(session, registration_id).debt == 20
        settlements = session.scalars(
            select(WalletTransaction).where(WalletTransaction.type == "settlement")
        ).all()
        assert len(settlements) == 1
        assert settlements[0].amount == -80
        assert session.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.action == "registration.settled")
        ) == 1


def test_web_settlement_ledger_key_and_actor_remain_compatible(
    management_environment,  # noqa: F811
):
    engine, settings = management_environment
    factory, _, (guest_id, _, registration_id, _) = setup(engine)
    key = "web-settlement-compatibility"
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        assert guest(client, "09120001925") == guest_id
        path = f"/api/me/registrations/{registration_id}/settlements"
        headers = {**write_headers(client), "Idempotency-Key": key}
        settled = client.post(path, headers=headers, json={"amount": 80})
        assert settled.status_code == 200, settled.text
        replay = client.post(path, headers=headers, json={"amount": 80})
        assert replay.json() == settled.json()

    with factory() as session:
        account = session.scalar(select(GuestAccount).where(GuestAccount.guest_id == guest_id))
        transaction = session.scalar(
            select(WalletTransaction).where(WalletTransaction.type == "settlement")
        )
        assert transaction.actor_type == "guest"
        assert transaction.actor_id == account.id
        assert transaction.idempotency_key == "settlement:" + hashlib.sha256(
            f"guest:{account.id}:{key}".encode()
        ).hexdigest()
        request = session.scalar(
            select(IdempotencyRequest).where(IdempotencyRequest.operation == "registration.settle")
        )
        assert request.actor_type == "guest"
        assert request.actor_id == account.id
        assert request.key == key
        audit = session.scalar(select(AuditLog).where(AuditLog.action == "registration.settled"))
        assert audit.actor_type == "guest"
        assert audit.actor_id == account.id
        assert audit.metadata_json["channel"] == "web"
        assert audit.metadata_json["idempotency_key"] == key
