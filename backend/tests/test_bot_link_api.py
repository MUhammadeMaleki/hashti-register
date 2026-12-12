from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_management import HEADERS, ORIGIN, login, management_environment, write_headers  # noqa: F401
from test_payments import guest as create_logged_in_guest

from app.core.database import build_session_factory
from app.main import create_app
from app.models import AuditLog, BotLink, Guest, Wallet
from app.repositories import bot as bot_repo
from app.seed import bootstrap_admin
from app.services.bot_links import (
    BALE_CODE_LENGTH,
    BotLinkError,
    consume_link_token,
    hash_link_token,
)


def with_bot_usernames(settings):
    return settings.model_copy(
        update={
            "telegram_bot_username": "hashti_tg_bot",
            "bale_bot_username": "hashti_bale_bot",
            "telegram_bot_enabled": False,
            "bale_bot_enabled": False,
        }
    )


def test_guest_bot_link_api_auth_csrf_origin_issuance_replacement_and_unlink(
    management_environment,  # noqa: F811
):
    engine, base_settings = management_environment
    settings = with_bot_usernames(base_settings)
    factory = build_session_factory(engine)
    with factory() as session:
        bootstrap_admin(session, username="boss", full_name="مدیر", password="boss-password-123")

    app = create_app(settings)
    with (
        TestClient(app, base_url=ORIGIN) as anonymous,
        TestClient(app, base_url=ORIGIN) as admin_client,
        TestClient(app, base_url=ORIGIN) as guest_client,
    ):
        # Anonymous and wrong-role access are rejected.
        assert anonymous.get("/api/me/bot-links").status_code == 401
        assert (
            anonymous.post(
                "/api/me/bot-links/tokens", headers=HEADERS, json={"platform": "telegram"}
            ).status_code
            == 403
        )
        login(admin_client, "boss", "boss-password-123")
        assert admin_client.get("/api/me/bot-links").status_code == 403
        assert (
            admin_client.post(
                "/api/me/bot-links/tokens",
                headers=write_headers(admin_client),
                json={"platform": "telegram"},
            ).status_code
            == 403
        )

        guest_id = create_logged_in_guest(guest_client, "09120001001")

        # Missing CSRF or invalid Origin are rejected on write endpoints.
        assert (
            guest_client.post(
                "/api/me/bot-links/tokens", headers=HEADERS, json={"platform": "telegram"}
            ).status_code
            == 403
        )
        assert (
            guest_client.post(
                "/api/me/bot-links/tokens",
                headers={**write_headers(guest_client), "Origin": "https://evil.example"},
                json={"platform": "telegram"},
            ).status_code
            == 403
        )
        assert (
            guest_client.delete("/api/me/bot-links/telegram", headers=HEADERS).status_code == 403
        )

        # short_code is rejected for telegram.
        assert (
            guest_client.post(
                "/api/me/bot-links/tokens",
                headers=write_headers(guest_client),
                json={"platform": "telegram", "short_code": True},
            ).status_code
            == 422
        )

        initial = guest_client.get("/api/me/bot-links")
        assert initial.status_code == 200
        assert initial.json()["links"] == [
            {
                "platform": "telegram",
                "linked": False,
                "bot_enabled": False,
                "bot_username": "hashti_tg_bot",
                "linked_via": None,
                "linked_at": None,
            },
            {
                "platform": "bale",
                "linked": False,
                "bot_enabled": False,
                "bot_username": "hashti_bale_bot",
                "linked_via": None,
                "linked_at": None,
            },
        ]

        # Issue self-service Telegram token (10 minutes TTL, Cache-Control: no-store).
        issued = guest_client.post(
            "/api/me/bot-links/tokens",
            headers=write_headers(guest_client),
            json={"platform": "telegram"},
        )
        assert issued.status_code == 201, issued.text
        assert issued.headers["cache-control"] == "no-store"
        body = issued.json()
        assert body["platform"] == "telegram"
        assert body["is_short_code"] is False
        assert body["deep_link"] == f"https://t.me/hashti_tg_bot?start={body['token']}"
        expires_at = datetime.fromisoformat(body["expires_at"])
        assert timedelta(minutes=9) < expires_at - datetime.now(UTC) <= timedelta(
            minutes=10, seconds=5
        )

        # Consume token, then verify status and controlled replacement via a second token.
        with factory() as session:
            first_link = consume_link_token(
                session,
                platform="telegram",
                raw_token=body["token"],
                platform_user_id=10101,
                platform_chat_id=20101,
            )
            assert first_link.status == "linked"
            assert first_link.link is not None and first_link.link.guest_id == guest_id

        linked_view = guest_client.get("/api/me/bot-links").json()["links"]
        assert linked_view[0]["linked"] is True
        assert linked_view[0]["linked_via"] == "web_token"
        assert linked_view[1]["linked"] is False

        second = guest_client.post(
            "/api/me/bot-links/tokens",
            headers=write_headers(guest_client),
            json={"platform": "telegram"},
        )
        assert second.status_code == 201
        with factory() as session:
            replaced = consume_link_token(
                session,
                platform="telegram",
                raw_token=second.json()["token"],
                platform_user_id=10102,
                platform_chat_id=20102,
            )
            assert replaced.status == "replaced"
            assert replaced.replaced_link_id == first_link.link.id
            old_row = session.get(BotLink, first_link.link.id)
            assert old_row.revoked_reason == "replaced"

        # Issue Bale short code (8 chars, 10 minutes TTL).
        bale_code = guest_client.post(
            "/api/me/bot-links/tokens",
            headers=write_headers(guest_client),
            json={"platform": "bale", "short_code": True},
        )
        assert bale_code.status_code == 201, bale_code.text
        assert bale_code.headers["cache-control"] == "no-store"
        assert bale_code.json()["is_short_code"] is True
        assert bale_code.json()["deep_link"] is None
        assert len(bale_code.json()["token"]) == BALE_CODE_LENGTH

        # Unlink Telegram self-service.
        unlinked = guest_client.delete(
            "/api/me/bot-links/telegram", headers=write_headers(guest_client)
        )
        assert unlinked.status_code == 204
        assert (
            guest_client.delete(
                "/api/me/bot-links/telegram", headers=write_headers(guest_client)
            ).status_code
            == 404
        )
        assert guest_client.get("/api/me/bot-links").json()["links"][0]["linked"] is False

        # Raw tokens must never appear in AuditLog.
        with factory() as session:
            audits = session.scalars(select(AuditLog)).all()
            serialized = str([(row.action, row.after_json, row.metadata_json) for row in audits])
            assert body["token"] not in serialized
            assert second.json()["token"] not in serialized
            assert bale_code.json()["token"] not in serialized


def test_staff_self_service_and_admin_guest_bot_link_management_api(
    management_environment,  # noqa: F811
):
    engine, base_settings = management_environment
    settings = with_bot_usernames(base_settings)
    factory = build_session_factory(engine)
    with factory() as session:
        bootstrap_admin(session, username="boss", full_name="مدیر", password="boss-password-123")

    app = create_app(settings)
    with (
        TestClient(app, base_url=ORIGIN) as boss_client,
        TestClient(app, base_url=ORIGIN) as sec_client,
        TestClient(app, base_url=ORIGIN) as guest_client,
    ):
        login(boss_client, "boss", "boss-password-123")
        sec_id = boss_client.post(
            "/api/admin/users",
            headers=write_headers(boss_client),
            json={"username": "sec", "full_name": "دبیر", "password": "secretary-password-123"},
        ).json()["id"]
        login(sec_client, "sec", "secretary-password-123")
        create_logged_in_guest(guest_client, "09120001002")

        with factory() as session, session.begin():
            no_web_guest = Guest(first_name="بدون", last_name="وب", phone="09120001003")
            session.add(no_web_guest)
            session.flush()
            session.add(Wallet(guest_id=no_web_guest.id, balance=0))
            guest_id = no_web_guest.id

        # Guest cannot access any admin bot-link route.
        assert guest_client.get("/api/admin/me/bot-links").status_code == 403
        assert (
            guest_client.post(
                "/api/admin/me/bot-links/tokens",
                headers=write_headers(guest_client),
                json={"platform": "telegram"},
            ).status_code
            == 403
        )
        assert guest_client.get(f"/api/admin/guests/{guest_id}/bot-links").status_code == 403
        assert (
            guest_client.post(
                f"/api/admin/guests/{guest_id}/bot-link-tokens",
                headers=write_headers(guest_client),
                json={"platform": "telegram"},
            ).status_code
            == 403
        )
        assert (
            guest_client.delete(
                f"/api/admin/guests/{guest_id}/bot-links/telegram",
                headers=write_headers(guest_client),
            ).status_code
            == 403
        )

        # Staff self-service: CSRF check, issue 10m token, consume, check status, unlink.
        assert (
            sec_client.post(
                "/api/admin/me/bot-links/tokens", headers=HEADERS, json={"platform": "telegram"}
            ).status_code
            == 403
        )
        staff_token = sec_client.post(
            "/api/admin/me/bot-links/tokens",
            headers=write_headers(sec_client),
            json={"platform": "telegram"},
        )
        assert staff_token.status_code == 201
        assert staff_token.headers["cache-control"] == "no-store"
        staff_exp = datetime.fromisoformat(staff_token.json()["expires_at"])
        assert timedelta(minutes=9) < staff_exp - datetime.now(UTC) <= timedelta(
            minutes=10, seconds=5
        )
        with factory() as session:
            assert (
                consume_link_token(
                    session,
                    platform="telegram",
                    raw_token=staff_token.json()["token"],
                    platform_user_id=10201,
                    platform_chat_id=20201,
                ).status
                == "linked"
            )
        assert sec_client.get("/api/admin/me/bot-links").json()["links"][0]["linked"] is True
        assert (
            sec_client.delete(
                "/api/admin/me/bot-links/telegram", headers=write_headers(sec_client)
            ).status_code
            == 204
        )
        assert sec_client.get("/api/admin/me/bot-links").json()["links"][0]["linked"] is False

        # Active secretary manages a guest without a web account.
        assert sec_client.get("/api/admin/guests/999999/bot-links").status_code == 404
        assert (
            sec_client.delete(
                "/api/admin/guests/999999/bot-links/telegram", headers=write_headers(sec_client)
            ).status_code
            == 404
        )

        # Issue 24h admin token for guest.
        admin_token = sec_client.post(
            f"/api/admin/guests/{guest_id}/bot-link-tokens",
            headers=write_headers(sec_client),
            json={"platform": "telegram"},
        )
        assert admin_token.status_code == 201, admin_token.text
        assert admin_token.headers["cache-control"] == "no-store"
        admin_exp = datetime.fromisoformat(admin_token.json()["expires_at"])
        assert timedelta(hours=23, minutes=59) < admin_exp - datetime.now(UTC)

        # Consume admin token and verify status via admin GET route.
        with factory() as session:
            guest_link = consume_link_token(
                session,
                platform="telegram",
                raw_token=admin_token.json()["token"],
                platform_user_id=10301,
                platform_chat_id=20301,
            )
            assert guest_link.status == "linked"
            assert guest_link.link is not None and guest_link.link.linked_via == "admin_token"

        guest_links_resp = sec_client.get(f"/api/admin/guests/{guest_id}/bot-links")
        assert guest_links_resp.status_code == 200
        assert guest_links_resp.json()["guest_id"] == guest_id
        assert guest_links_resp.json()["links"][0]["linked"] is True
        assert guest_links_resp.json()["links"][0]["linked_via"] == "admin_token"

        # Issue a pending token, then admin-revoke the guest's link; pending token is also revoked.
        pending_token = sec_client.post(
            f"/api/admin/guests/{guest_id}/bot-link-tokens",
            headers=write_headers(sec_client),
            json={"platform": "telegram"},
        )
        assert pending_token.status_code == 201
        revoked = sec_client.delete(
            f"/api/admin/guests/{guest_id}/bot-links/telegram", headers=write_headers(sec_client)
        )
        assert revoked.status_code == 204
        assert (
            sec_client.get(f"/api/admin/guests/{guest_id}/bot-links").json()["links"][0]["linked"]
            is False
        )

        with factory() as session:
            stored_link = session.get(BotLink, guest_link.link.id)
            assert stored_link.revoked_at is not None
            assert stored_link.revoked_reason == "admin_revoked"
            pending_row = bot_repo.token_by_hash(
                session, hash_link_token(pending_token.json()["token"])
            )
            assert pending_row is not None and pending_row.revoked_at is not None
            audit_row = session.scalar(
                select(AuditLog)
                .where(
                    AuditLog.action == "bot_link.revoked",
                    AuditLog.entity_id == guest_link.link.id,
                )
            )
            assert audit_row is not None
            assert audit_row.actor_type == "user"
            assert audit_row.actor_id == sec_id
            assert audit_row.metadata_json["reason"] == "admin_revoked"
            session.rollback()
            with pytest.raises(BotLinkError) as revoked_token_err:
                consume_link_token(
                    session,
                    platform="telegram",
                    raw_token=pending_token.json()["token"],
                    platform_user_id=10302,
                    platform_chat_id=20302,
                )
            assert revoked_token_err.value.code == "token_invalid"

        # Expired token issued by admin cannot be consumed.
        exp_resp = boss_client.post(
            f"/api/admin/guests/{guest_id}/bot-link-tokens",
            headers=write_headers(boss_client),
            json={"platform": "bale"},
        )
        assert exp_resp.status_code == 201
        with factory() as session, session.begin():
            row = bot_repo.token_by_hash(
                session, hash_link_token(exp_resp.json()["token"]), lock=True
            )
            row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        with factory() as session, pytest.raises(BotLinkError) as exp_err:
            consume_link_token(
                session,
                platform="bale",
                raw_token=exp_resp.json()["token"],
                platform_user_id=10309,
                platform_chat_id=20309,
            )
        assert exp_err.value.code == "token_invalid"

        # Deactivated secretary loses access immediately.
        assert (
            boss_client.patch(
                f"/api/admin/users/{sec_id}",
                headers=write_headers(boss_client),
                json={"is_active": False},
            ).status_code
            == 200
        )
        assert sec_client.get(f"/api/admin/guests/{guest_id}/bot-links").status_code == 401
