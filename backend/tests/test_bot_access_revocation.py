from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_management import ORIGIN, login, management_environment, write_headers  # noqa: F401

from app.core.database import build_session_factory
from app.main import create_app
from app.models import (
    AuditLog,
    AuthSession,
    BotLink,
    BotLinkToken,
    Event,
    EventSecretary,
    Guest,
    GuestAccount,
    User,
    Wallet,
)
from app.repositories import bot as bot_repo
from app.schemas.management import UpdateSecretary
from app.seed import bootstrap_admin
from app.services.actor import active_bot_guest_context
from app.services.auth import Actor, register_guest, set_guest_account_active
from app.services.management import update_secretary


def test_deactivating_secretary_revokes_bot_links_and_unused_tokens_atomically(
    management_environment, monkeypatch  # noqa: F811
):
    engine, settings = management_environment
    factory = build_session_factory(engine)
    with factory() as session:
        bootstrap_admin(session, username="boss", full_name="مدیر", password="boss-password-123")

    with (
        TestClient(create_app(settings), base_url=ORIGIN) as boss_client,
        TestClient(create_app(settings), base_url=ORIGIN) as sec_client,
    ):
        login(boss_client, "boss", "boss-password-123")
        sec_id = boss_client.post(
            "/api/admin/users",
            headers=write_headers(boss_client),
            json={"username": "sec1", "full_name": "دبیر یک", "password": "secretary-password-1"},
        ).json()["id"]
        other_sec_id = boss_client.post(
            "/api/admin/users",
            headers=write_headers(boss_client),
            json={"username": "sec2", "full_name": "دبیر دو", "password": "secretary-password-2"},
        ).json()["id"]
        login(sec_client, "sec1", "secretary-password-1")

        now = datetime.now(UTC)
        with factory() as session, session.begin():
            boss_id = session.scalar(select(User.id).where(User.username == "boss"))
            event = Event(event_number=801, title="هشتی ابطال دبیر")
            dual_guest = Guest(first_name="نقش", last_name="دوگانه", phone="09120000801")
            session.add_all([event, dual_guest])
            session.flush()
            session.add(Wallet(guest_id=dual_guest.id))
            session.add_all(
                [
                    EventSecretary(event_id=event.id, user_id=sec_id),
                    EventSecretary(event_id=event.id, user_id=other_sec_id),
                ]
            )
            sec_tg = BotLink(
                platform="telegram",
                platform_user_id=7801,
                platform_chat_id=8801,
                actor_type="user",
                user_id=sec_id,
                linked_via="web_token",
            )
            sec_bale = BotLink(
                platform="bale",
                platform_user_id=7802,
                platform_chat_id=8802,
                actor_type="user",
                user_id=sec_id,
                linked_via="web_token",
            )
            dual_guest_link = BotLink(
                platform="telegram",
                platform_user_id=7801,
                platform_chat_id=8801,
                actor_type="guest",
                guest_id=dual_guest.id,
                linked_via="share_contact",
            )
            other_sec_link = BotLink(
                platform="telegram",
                platform_user_id=7803,
                platform_chat_id=8803,
                actor_type="user",
                user_id=other_sec_id,
                linked_via="web_token",
            )
            unused_token = BotLinkToken(
                token_hash="sec1-unused-token-hash",
                platform="telegram",
                actor_type="user",
                user_id=sec_id,
                issued_by_type="user",
                issued_by_id=sec_id,
                expires_at=now + timedelta(minutes=10),
            )
            used_token = BotLinkToken(
                token_hash="sec1-used-token-hash",
                platform="bale",
                actor_type="user",
                user_id=sec_id,
                issued_by_type="user",
                issued_by_id=sec_id,
                expires_at=now + timedelta(minutes=10),
                used_at=now - timedelta(minutes=1),
            )
            other_token = BotLinkToken(
                token_hash="sec2-unused-token-hash",
                platform="telegram",
                actor_type="user",
                user_id=other_sec_id,
                issued_by_type="user",
                issued_by_id=other_sec_id,
                expires_at=now + timedelta(minutes=10),
            )
            session.add_all(
                [
                    sec_tg,
                    sec_bale,
                    dual_guest_link,
                    other_sec_link,
                    unused_token,
                    used_token,
                    other_token,
                ]
            )
            session.flush()
            event_id = event.id
            sec_tg_id, sec_bale_id = sec_tg.id, sec_bale.id
            dual_guest_link_id, other_sec_link_id = dual_guest_link.id, other_sec_link.id
            unused_token_id, used_token_id, other_token_id = (
                unused_token.id,
                used_token.id,
                other_token.id,
            )

        # Password change alone revokes web sessions but keeps bot links and tokens intact.
        pwd_change = boss_client.patch(
            f"/api/admin/users/{sec_id}",
            headers=write_headers(boss_client),
            json={"new_password": "secretary-password-new"},
        )
        assert pwd_change.status_code == 200
        with factory() as session:
            assert session.get(BotLink, sec_tg_id).revoked_at is None
            assert session.get(BotLink, sec_bale_id).revoked_at is None
            assert session.get(BotLinkToken, unused_token_id).revoked_at is None

        # Simulate rollback when bot revocation fails inside update_secretary.
        login(sec_client, "sec1", "secretary-password-new")

        def fail_revoke(*args, **kwargs):
            raise RuntimeError("simulated bot revoke failure")

        monkeypatch.setattr("app.services.management.revoke_user_bot_access", fail_revoke)
        with (
            factory() as session,
            pytest.raises(RuntimeError, match="simulated bot revoke failure"),
        ):
            update_secretary(
                session,
                sec_id,
                UpdateSecretary(is_active=False),
                Actor(type="user", id=boss_id, session_id=1, role="super_admin"),
                settings,
            )
        with factory() as session:
            assert session.get(User, sec_id).is_active is True
            assert session.get(BotLink, sec_tg_id).revoked_at is None
            assert sec_client.get("/api/auth/session").status_code == 200

        monkeypatch.undo()
        deactivated = boss_client.patch(
            f"/api/admin/users/{sec_id}",
            headers=write_headers(boss_client),
            json={"is_active": False},
        )
        assert deactivated.status_code == 200
        assert sec_client.get("/api/auth/session").status_code == 401

        with factory() as session:
            tg_row = session.get(BotLink, sec_tg_id)
            bale_row = session.get(BotLink, sec_bale_id)
            assert tg_row.revoked_at is not None and tg_row.revoked_reason == "user_deactivated"
            assert bale_row.revoked_at is not None and bale_row.revoked_reason == "user_deactivated"
            assert session.get(BotLinkToken, unused_token_id).revoked_at is not None
            assert session.get(BotLinkToken, used_token_id).revoked_at is None
            # Dual-role guest link and other secretary links/tokens stay untouched.
            assert session.get(BotLink, dual_guest_link_id).revoked_at is None
            assert session.get(BotLink, other_sec_link_id).revoked_at is None
            assert session.get(BotLinkToken, other_token_id).revoked_at is None
            active_staff = bot_repo.active_staff_links_for_event(session, event_id)
            assert [link.id for link in active_staff] == [other_sec_link_id]
            audits = session.scalars(
                select(AuditLog)
                .where(AuditLog.action == "bot_link.revoked")
                .order_by(AuditLog.id)
            ).all()
            assert {row.entity_id for row in audits} == {sec_tg_id, sec_bale_id}
            assert {row.metadata_json["channel"] for row in audits} == {"telegram", "bale"}


def test_deactivating_guest_account_revokes_bot_links_tokens_and_blocks_context(
    management_environment, monkeypatch  # noqa: F811
):
    engine, settings = management_environment
    factory = build_session_factory(engine)
    with factory() as session:
        bootstrap_admin(session, username="boss", full_name="مدیر", password="boss-password-123")
    with factory() as session:
        guest_id, account_id = register_guest(
            session,
            first_name="مهمان",
            last_name="فعال",
            phone="09120000802",
            password="guest-password-123",
            settings=settings,
        )
        other_guest_id, _ = register_guest(
            session,
            first_name="مهمان",
            last_name="دیگر",
            phone="09120000803",
            password="guest-password-123",
            settings=settings,
        )

    now = datetime.now(UTC)
    with factory() as session, session.begin():
        boss_id = session.scalar(select(User.id).where(User.username == "boss"))
        web_session = AuthSession(
            actor_type="guest",
            actor_id=account_id,
            refresh_token_hash="guest-active-refresh-hash",
            expires_at=now + timedelta(days=7),
        )
        tg_link = BotLink(
            platform="telegram",
            platform_user_id=7811,
            platform_chat_id=8811,
            actor_type="guest",
            guest_id=guest_id,
            linked_via="share_contact",
        )
        bale_link = BotLink(
            platform="bale",
            platform_user_id=7812,
            platform_chat_id=8812,
            actor_type="guest",
            guest_id=guest_id,
            linked_via="web_token",
        )
        other_link = BotLink(
            platform="telegram",
            platform_user_id=7813,
            platform_chat_id=8813,
            actor_type="guest",
            guest_id=other_guest_id,
            linked_via="share_contact",
        )
        unused_token = BotLinkToken(
            token_hash="guest-unused-token-hash",
            platform="telegram",
            actor_type="guest",
            guest_id=guest_id,
            issued_by_type="guest",
            issued_by_id=account_id,
            expires_at=now + timedelta(minutes=10),
        )
        used_token = BotLinkToken(
            token_hash="guest-used-token-hash",
            platform="bale",
            actor_type="guest",
            guest_id=guest_id,
            issued_by_type="guest",
            issued_by_id=account_id,
            expires_at=now + timedelta(minutes=10),
            used_at=now - timedelta(minutes=1),
        )
        other_token = BotLinkToken(
            token_hash="other-guest-unused-hash",
            platform="telegram",
            actor_type="guest",
            guest_id=other_guest_id,
            issued_by_type="guest",
            issued_by_id=other_guest_id,
            expires_at=now + timedelta(minutes=10),
        )
        session.add_all(
            [web_session, tg_link, bale_link, other_link, unused_token, used_token, other_token]
        )
        session.flush()
        web_session_id = web_session.id
        tg_link_id, bale_link_id, other_link_id = tg_link.id, bale_link.id, other_link.id
        unused_token_id, used_token_id, other_token_id = (
            unused_token.id,
            used_token.id,
            other_token.id,
        )

    boss_actor = Actor(type="user", id=boss_id, session_id=1, role="super_admin")
    with factory() as session:
        context = active_bot_guest_context(session, session.get(BotLink, tg_link_id))
        assert context is not None
        assert context.owner_guest_id == guest_id

    # Verify full rollback on failure inside set_guest_account_active.
    def fail_guest_revoke(*args, **kwargs):
        raise RuntimeError("simulated guest bot revoke failure")

    monkeypatch.setattr("app.services.auth.revoke_guest_bot_access", fail_guest_revoke)
    with (
        factory() as session,
        pytest.raises(RuntimeError, match="simulated guest bot revoke failure"),
    ):
        set_guest_account_active(session, guest_id=guest_id, is_active=False, actor=boss_actor)
    with factory() as session:
        assert session.get(GuestAccount, account_id).is_active is True
        assert session.get(AuthSession, web_session_id).revoked_at is None
        assert session.get(BotLink, tg_link_id).revoked_at is None

    monkeypatch.undo()
    with factory() as session:
        assert (
            set_guest_account_active(session, guest_id=guest_id, is_active=False, actor=boss_actor)
            is False
        )

    with factory() as session:
        assert session.get(GuestAccount, account_id).is_active is False
        assert session.get(AuthSession, web_session_id).revoked_at is not None
        tg_row = session.get(BotLink, tg_link_id)
        bale_row = session.get(BotLink, bale_link_id)
        assert tg_row.revoked_at is not None
        assert tg_row.revoked_reason == "guest_account_deactivated"
        assert bale_row.revoked_at is not None
        assert bale_row.revoked_reason == "guest_account_deactivated"
        assert session.get(BotLinkToken, unused_token_id).revoked_at is not None
        assert session.get(BotLinkToken, used_token_id).revoked_at is None
        assert session.get(BotLink, other_link_id).revoked_at is None
        assert session.get(BotLinkToken, other_token_id).revoked_at is None
        assert bot_repo.active_guest_links(session, guest_id) == []
        assert active_bot_guest_context(session, tg_row) is None

        # Defense-in-depth: even if a link row had revoked_at=None, inactive GuestAccount blocks it.
        unrevoked_probe = BotLink(
            id=999999,
            platform="telegram",
            platform_user_id=7899,
            platform_chat_id=8899,
            actor_type="guest",
            guest_id=guest_id,
            linked_via="share_contact",
        )
        assert active_bot_guest_context(session, unrevoked_probe) is None


def test_safe_delete_guest_rejects_bot_links_and_tokens_including_expired_or_used(
    management_environment,  # noqa: F811
):
    engine, settings = management_environment
    factory = build_session_factory(engine)
    with factory() as session:
        bootstrap_admin(session, username="boss", full_name="مدیر", password="boss-password-123")

    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        login(client, "boss", "boss-password-123")

        def create_guest_via_api(suffix: str) -> int:
            response = client.post(
                "/api/admin/guests",
                headers=write_headers(client),
                json={"first_name": "مخاطب", "last_name": suffix, "phone": f"091200008{suffix}"},
            )
            assert response.status_code == 201, response.text
            return response.json()["id"]

        clean_id = create_guest_via_api("10")
        active_link_guest = create_guest_via_api("11")
        revoked_link_guest = create_guest_via_api("12")
        expired_token_guest = create_guest_via_api("13")
        used_token_guest = create_guest_via_api("14")
        revoked_token_guest = create_guest_via_api("15")

        now = datetime.now(UTC)
        with factory() as session, session.begin():
            boss_id = session.scalar(select(User.id).where(User.username == "boss"))
            session.add_all(
                [
                    BotLink(
                        platform="telegram",
                        platform_user_id=7821,
                        platform_chat_id=8821,
                        actor_type="guest",
                        guest_id=active_link_guest,
                        linked_via="share_contact",
                    ),
                    BotLink(
                        platform="bale",
                        platform_user_id=7822,
                        platform_chat_id=8822,
                        actor_type="guest",
                        guest_id=revoked_link_guest,
                        linked_via="web_token",
                        revoked_at=now - timedelta(hours=1),
                        revoked_reason="user_unlinked",
                    ),
                    BotLinkToken(
                        token_hash="expired-guest-token-hash",
                        platform="telegram",
                        actor_type="guest",
                        guest_id=expired_token_guest,
                        issued_by_type="user",
                        issued_by_id=boss_id,
                        expires_at=now - timedelta(hours=2),
                    ),
                    BotLinkToken(
                        token_hash="used-guest-token-hash",
                        platform="bale",
                        actor_type="guest",
                        guest_id=used_token_guest,
                        issued_by_type="user",
                        issued_by_id=boss_id,
                        expires_at=now + timedelta(hours=2),
                        used_at=now - timedelta(minutes=5),
                    ),
                    BotLinkToken(
                        token_hash="revoked-guest-token-hash",
                        platform="telegram",
                        actor_type="guest",
                        guest_id=revoked_token_guest,
                        issued_by_type="user",
                        issued_by_id=boss_id,
                        expires_at=now + timedelta(hours=2),
                        revoked_at=now - timedelta(minutes=5),
                    ),
                ]
            )

        # Clean guest without bot records still deletes with 204.
        deleted = client.delete(f"/api/admin/guests/{clean_id}", headers=write_headers(client))
        assert deleted.status_code == 204
        with factory() as session:
            assert session.get(Guest, clean_id) is None

        # Any bot_link or bot_link_token (active, revoked, expired, or used) blocks deletion.
        for blocked_id in (
            active_link_guest,
            revoked_link_guest,
            expired_token_guest,
            used_token_guest,
            revoked_token_guest,
        ):
            response = client.delete(
                f"/api/admin/guests/{blocked_id}", headers=write_headers(client)
            )
            assert response.status_code == 409, (blocked_id, response.text)
            assert response.json()["detail"] == "guest_has_history"
            with factory() as session:
                assert session.get(Guest, blocked_id) is not None
