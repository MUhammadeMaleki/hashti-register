import logging
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from test_management import ORIGIN, management_environment  # noqa: F401

from app.api.bot_webhooks import (
    WebhookSecretRedactionFilter,
    install_webhook_log_filter,
    redact_webhook_secrets,
)
from app.bot.clients.base import BotDeliveryError
from app.bot.router import PermanentUpdateError, UpdateResult, process_update
from app.core.database import build_session_factory
from app.main import create_app
from app.models import BotConversation, BotProcessedUpdate

TEST_BALE_SECRET = "super_secret_bale_webhook_token_1234567890"


def private_message(update_id: int, text: str = "سلام") -> dict:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id + 10,
            "from": {"id": 5001},
            "chat": {"id": 6001, "type": "private"},
            "text": text,
        },
    }


def test_router_three_stage_dedup_reclaim_private_filter_and_error_modes(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    handled: list[int] = []
    now = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)

    def spy_handler(session_factory, update, client):
        handled.append(update.update_id)

    # 1. First private update -> PROCESSED; duplicate -> DUPLICATE_FINAL.
    assert (
        process_update(
            factory,
            platform="bale",
            raw_update=private_message(101),
            handler=spy_handler,
            now_fn=lambda: now,
        )
        == UpdateResult.PROCESSED
    )
    assert (
        process_update(
            factory,
            platform="bale",
            raw_update=private_message(101),
            handler=spy_handler,
            now_fn=lambda: now,
        )
        == UpdateResult.DUPLICATE_FINAL
    )
    assert handled == [101]

    # 2. Group, supergroup, channel, and unsupported updates are ignored without FSM rows.
    for uid, chat_type in ((102, "group"), (103, "supergroup"), (104, "channel")):
        res = process_update(
            factory,
            platform="bale",
            raw_update={
                "update_id": uid,
                "message": {
                    "message_id": uid,
                    "from": {"id": 5001},
                    "chat": {"id": -1000 - uid, "type": chat_type},
                    "text": "hello",
                },
            },
            handler=spy_handler,
            now_fn=lambda: now,
        )
        assert res == UpdateResult.PROCESSED
    assert handled == [101]
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(BotConversation)) == 0

    # 3. Active processing row (<60s) returns IN_PROGRESS; stale row (>=60s) is reclaimed.
    with factory() as session, session.begin():
        session.add(
            BotProcessedUpdate(
                platform="bale",
                update_id=201,
                status="processing",
                received_at=now - timedelta(seconds=20),
                updated_at=now - timedelta(seconds=20),
            )
        )
        session.add(
            BotProcessedUpdate(
                platform="bale",
                update_id=202,
                status="processing",
                received_at=now - timedelta(seconds=90),
                updated_at=now - timedelta(seconds=61),
            )
        )
    assert (
        process_update(
            factory,
            platform="bale",
            raw_update=private_message(201),
            handler=spy_handler,
            now_fn=lambda: now,
        )
        == UpdateResult.IN_PROGRESS
    )
    assert (
        process_update(
            factory,
            platform="bale",
            raw_update=private_message(202),
            handler=spy_handler,
            now_fn=lambda: now,
        )
        == UpdateResult.PROCESSED
    )
    assert handled == [101, 202]

    # 4. Malformed payloads without update_id or permanent handler errors -> FAILED_PERMANENT.
    assert process_update(factory, platform="bale", raw_update="bad") == (
        UpdateResult.FAILED_PERMANENT
    )
    assert process_update(factory, platform="bale", raw_update={"message": {}}) == (
        UpdateResult.FAILED_PERMANENT
    )

    def permanent_fail(sf, upd, cli):
        raise PermanentUpdateError("corrupt payload")

    assert (
        process_update(
            factory,
            platform="bale",
            raw_update=private_message(301),
            handler=permanent_fail,
            now_fn=lambda: now,
        )
        == UpdateResult.FAILED_PERMANENT
    )
    assert (
        process_update(
            factory,
            platform="bale",
            raw_update=private_message(301),
            handler=spy_handler,
            now_fn=lambda: now,
        )
        == UpdateResult.DUPLICATE_FINAL
    )
    with factory() as session:
        perm_row = session.get(BotProcessedUpdate, ("bale", 301))
        assert perm_row.status == "failed_permanent" and "corrupt payload" in perm_row.last_error

    # 5. Transient infrastructure errors release processing row so retry succeeds immediately.
    attempts = 0

    def transient_once(sf, upd, cli):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OperationalError("SELECT 1", {}, Exception("db connection dropped"))
        if attempts == 2:
            raise BotDeliveryError("temporary network glitch", permanent=False)
        handled.append(upd.update_id)

    assert (
        process_update(
            factory,
            platform="bale",
            raw_update=private_message(401),
            handler=transient_once,
            now_fn=lambda: now,
        )
        == UpdateResult.TRANSIENT_ERROR
    )
    assert (
        process_update(
            factory,
            platform="bale",
            raw_update=private_message(401),
            handler=transient_once,
            now_fn=lambda: now,
        )
        == UpdateResult.TRANSIENT_ERROR
    )
    assert (
        process_update(
            factory,
            platform="bale",
            raw_update=private_message(401),
            handler=transient_once,
            now_fn=lambda: now,
        )
        == UpdateResult.PROCESSED
    )
    assert handled == [101, 202, 401]


def test_bale_webhook_secret_status_codes_dedup_and_log_redaction(
    management_environment, monkeypatch  # noqa: F811
):
    engine, base_settings = management_environment
    disabled_app = create_app(base_settings)
    with TestClient(disabled_app, base_url=ORIGIN) as disabled_client:
        assert (
            disabled_client.post(
                f"/api/bot/webhooks/bale/{TEST_BALE_SECRET}", json=private_message(1)
            ).status_code
            == 403
        )

    enabled_settings = base_settings.model_copy(
        update={
            "bale_bot_enabled": True,
            "bale_bot_token": SecretStr("12345:fake-bale-token"),
            "bale_bot_username": "hashti_bale",
            "bale_webhook_secret": SecretStr(TEST_BALE_SECRET),
        }
    )
    dispatch_scheduled = 0

    def spy_schedule(bg, req):
        nonlocal dispatch_scheduled
        dispatch_scheduled += 1

    monkeypatch.setattr("app.api.bot_webhooks.schedule_outbox_dispatch", spy_schedule)

    app = create_app(enabled_settings)
    handled: list[int] = []
    should_fail_transient = False

    def webhook_handler(sf, upd, cli):
        if should_fail_transient:
            raise OperationalError("SELECT 1", {}, Exception("temp db down"))
        handled.append(upd.update_id)

    class DummyBaleClient:
        def normalize_update(self, raw):
            from app.bot.clients.base import parse_bot_api_update

            return parse_bot_api_update("bale", raw)

    with TestClient(app, base_url=ORIGIN) as client:
        app.state.bot_update_handler = webhook_handler
        app.state.bale_bot_client = DummyBaleClient()

        # Wrong secret -> 403.
        assert (
            client.post("/api/bot/webhooks/bale/wrong_secret_value", json=private_message(10))
            .status_code
            == 403
        )

        # Valid secret -> 200 PROCESSED + schedules outbox dispatch.
        ok = client.post(f"/api/bot/webhooks/bale/{TEST_BALE_SECRET}", json=private_message(10))
        assert ok.status_code == 200 and ok.json() == {"ok": True, "result": "PROCESSED"}
        assert handled == [10] and dispatch_scheduled == 1

        # Duplicate update_id -> 200 DUPLICATE_FINAL without re-running handler.
        dup = client.post(f"/api/bot/webhooks/bale/{TEST_BALE_SECRET}", json=private_message(10))
        assert dup.status_code == 200 and dup.json() == {"ok": True, "result": "DUPLICATE_FINAL"}
        assert handled == [10] and dispatch_scheduled == 1

        # Corrupted non-JSON payload -> 200 FAILED_PERMANENT.
        bad_json = client.post(
            f"/api/bot/webhooks/bale/{TEST_BALE_SECRET}",
            content=b"{not-valid-json",
            headers={"content-type": "application/json"},
        )
        assert bad_json.status_code == 200 and bad_json.json()["result"] == "FAILED_PERMANENT"

        # Transient error -> 503 Service Unavailable.
        should_fail_transient = True
        transient = client.post(
            f"/api/bot/webhooks/bale/{TEST_BALE_SECRET}", json=private_message(11)
        )
        assert transient.status_code == 503

    # Uvicorn access log filter scrubs secret path segment from both msg and args.
    install_webhook_log_filter()
    access_logger = logging.getLogger("uvicorn.access")
    assert any(isinstance(f, WebhookSecretRedactionFilter) for f in access_logger.filters)
    record = logging.LogRecord(
        name="uvicorn.access",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='%s - "%s %s HTTP/%s" %d',
        args=("127.0.0.1", "POST", f"/api/bot/webhooks/bale/{TEST_BALE_SECRET}", "1.1", 200),
        exc_info=None,
    )
    log_filter = WebhookSecretRedactionFilter()
    assert log_filter.filter(record) is True
    formatted = record.getMessage()
    assert TEST_BALE_SECRET not in formatted
    assert "/api/bot/webhooks/bale/[REDACTED]" in formatted
    assert (
        redact_webhook_secrets(f"POST /api/bot/webhooks/bale/{TEST_BALE_SECRET} HTTP/1.1")
        == "POST /api/bot/webhooks/bale/[REDACTED] HTTP/1.1"
    )
