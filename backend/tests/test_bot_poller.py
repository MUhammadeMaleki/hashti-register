import threading
from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import OperationalError
from test_management import management_environment  # noqa: F401

from app.bot.clients.base import BotDeliveryError, parse_bot_api_update
from app.bot.poller import TELEGRAM_BOT_COMMANDS, PollerAlreadyRunningError, TelegramPoller
from app.bot.router import PermanentUpdateError
from app.core.database import build_session_factory
from app.models import BotLink, BotOutbox, BotProcessedUpdate, Event, User


def tg_update(update_id: int, text: str = "سلام") -> dict:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id + 100,
            "from": {"id": 6101},
            "chat": {"id": 7101, "type": "private"},
            "text": text,
        },
    }


def test_telegram_command_menu_uses_hashti():
    commands = {entry["command"] for entry in TELEGRAM_BOT_COMMANDS}
    assert "hashti" in commands
    assert "events" not in commands


class FakePollTelegramClient:
    platform = "telegram"

    def __init__(self, responses: list[list[dict] | Exception]):
        self._responses = list(responses)
        self.delete_webhook_calls: list[bool] = []
        self.poll_offsets: list[int | None] = []
        self.sent_messages: list[tuple[int, str]] = []
        self.on_get_updates = None

    def delete_webhook(self, *, drop_pending_updates: bool = False) -> bool:
        self.delete_webhook_calls.append(drop_pending_updates)
        return True

    def get_updates(
        self,
        *,
        offset: int | None = None,
        timeout: int = 30,
        allowed_updates: tuple[str, ...] = ("message", "callback_query"),
    ) -> list[dict]:
        _ = (timeout, allowed_updates)
        self.poll_offsets.append(offset)
        if self.on_get_updates is not None:
            self.on_get_updates(offset)
        if not self._responses:
            return []
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt

    def normalize_update(self, raw: object):
        return parse_bot_api_update("telegram", raw)

    def send_message(self, chat_id: int, text: str, *, reply_markup: dict | None = None) -> int:
        _ = reply_markup
        self.sent_messages.append((chat_id, text))
        return 9000 + len(self.sent_messages)

    def send_photo(
        self,
        chat_id: int,
        photo: bytes,
        *,
        filename: str = "receipt.jpg",
        caption: str | None = None,
        reply_markup: dict | None = None,
    ) -> int:
        _ = (photo, filename, caption, reply_markup)
        return 9500

    def clear_reply_markup(self, chat_id: int, message_id: int) -> None:
        _ = (chat_id, message_id)


def test_poller_restart_on_processing_preserves_offset_and_reclaims_immediately(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    now = datetime.now(UTC)

    with factory() as session, session.begin():
        # Update 104 finished; update 105 stayed in 'processing' when previous poller crashed.
        session.add_all(
            [
                BotProcessedUpdate(
                    platform="telegram",
                    update_id=104,
                    status="processed",
                    received_at=now,
                    updated_at=now,
                ),
                BotProcessedUpdate(
                    platform="telegram",
                    update_id=105,
                    status="processing",
                    received_at=now,
                    updated_at=now,
                ),
            ]
        )

    handled: list[int] = []
    client = FakePollTelegramClient([[tg_update(105), tg_update(106)]])
    poller = TelegramPoller(
        engine=engine,
        session_factory=factory,
        client=client,  # type: ignore[arg-type]
        handler=lambda sf, upd, cli: handled.append(upd.update_id),
        lock_key=70001501,
        sleep_fn=lambda _: False,
        now_fn=lambda: now,
    )
    stats = poller.run(max_cycles=1)

    assert client.delete_webhook_calls == [False]
    assert stats.reclaimed_on_startup == 1
    assert stats.initial_offset == 105
    assert client.poll_offsets == [105]
    assert handled == [105, 106]
    assert stats.final_offset == 107
    with factory() as session:
        assert session.get(BotProcessedUpdate, ("telegram", 105)).status == "processed"
        assert session.get(BotProcessedUpdate, ("telegram", 106)).status == "processed"


def test_poller_strict_offset_advancement_backoff_and_post_update_outbox_dispatch(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    now = datetime.now(UTC)

    with factory() as session, session.begin():
        boss = User(
            username="poll-boss", full_name="مدیر", password_hash="hash", role="super_admin"
        )
        event = Event(event_number=1501, title="هشتی پولر")
        session.add_all([boss, event])
        session.flush()
        link = BotLink(
            platform="telegram",
            platform_user_id=15101,
            platform_chat_id=25101,
            actor_type="user",
            user_id=boss.id,
            linked_via="web_token",
        )
        session.add(link)
        session.flush()
        session.add(
            BotProcessedUpdate(
                platform="telegram",
                update_id=200,
                status="processed",
                received_at=now,
                updated_at=now,
            )
        )
        link_id, event_id = link.id, event.id

    handled: list[int] = []
    transient_failures_left = 2

    def tricky_handler(sf, upd, cli):
        nonlocal transient_failures_left
        if upd.update_id == 201 and transient_failures_left > 0:
            transient_failures_left -= 1
            raise OperationalError("SELECT 1", {}, Exception("db hiccup"))
        if upd.update_id == 202:
            raise PermanentUpdateError("bad structure")
        handled.append(upd.update_id)
        if upd.update_id == 201:
            # Enqueue an outbox row during update 201 so poller dispatches it right after!
            with sf() as s, s.begin():
                s.add(
                    BotOutbox(
                        dedup_key="poller-instant-dispatch",
                        platform="telegram",
                        bot_link_id=link_id,
                        chat_id=25101,
                        event_type="registration_created",
                        ref_entity_type="event",
                        ref_entity_id=event_id,
                        payload_json={
                            "event_number": 1501,
                            "event_title": "هشتی پولر",
                            "source": "telegram",
                            "successful_count": 1,
                            "active_count": 1,
                            "members": [
                                {
                                    "first_name": "تست",
                                    "last_name": "فوری",
                                    "phone": "09120001501",
                                    "is_new_guest": True,
                                }
                            ],
                        },
                        next_retry_at=now,
                    )
                )

    client = FakePollTelegramClient(
        [
            # Cycle 1: network error -> backoff 2s, offset stays 201.
            BotDeliveryError("network down", permanent=False),
            # Cycle 2: 201 transient DB error -> stops batch (202 skipped), backoff 5s, offset 201.
            [tg_update(201), tg_update(202)],
            # Cycle 3: 201 transient DB error again -> backoff 15s, offset stays 201.
            [tg_update(201), tg_update(202)],
            # Cycle 4: 201 succeeds (dispatches outbox!), 202 fails permanently (still advances!),
            # 200 duplicate_final (handled cleanly), 203 succeeds -> final offset 204.
            [tg_update(201), tg_update(202), tg_update(200), tg_update(203)],
        ]
    )
    poller = TelegramPoller(
        engine=engine,
        session_factory=factory,
        client=client,  # type: ignore[arg-type]
        handler=tricky_handler,
        lock_key=70001502,
        sleep_fn=lambda _: False,
        now_fn=lambda: now,
    )
    stats = poller.run(max_cycles=4)

    assert client.poll_offsets == [201, 201, 201, 201]
    assert stats.backoff_sleeps == [2, 5, 15]
    assert handled == [201, 203]
    assert stats.final_offset == 204
    assert len(client.sent_messages) == 1
    assert client.sent_messages[0][0] == 25101
    with factory() as session:
        assert session.get(BotProcessedUpdate, ("telegram", 201)).status == "processed"
        assert session.get(BotProcessedUpdate, ("telegram", 202)).status == "failed_permanent"
        assert session.get(BotProcessedUpdate, ("telegram", 203)).status == "processed"


def test_poller_advisory_lock_prevents_dual_instance_and_graceful_shutdown_releases_lock(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    lock_key = 70001503
    in_handler = threading.Event()
    allow_finish = threading.Event()
    stop_event = threading.Event()
    handled: list[int] = []

    def blocking_handler(sf, upd, cli):
        handled.append(upd.update_id)
        if upd.update_id == 301:
            in_handler.set()
            allow_finish.wait(timeout=10)

    first_client = FakePollTelegramClient([[tg_update(301), tg_update(302)]])
    first_poller = TelegramPoller(
        engine=engine,
        session_factory=factory,
        client=first_client,  # type: ignore[arg-type]
        handler=blocking_handler,
        lock_key=lock_key,
        stop_event=stop_event,
        sleep_fn=lambda _: False,
    )

    first_stats: list = []
    worker = threading.Thread(target=lambda: first_stats.append(first_poller.run(max_cycles=2)))
    worker.start()
    assert in_handler.wait(timeout=10)

    # While first poller holds advisory lock, a second poller with same lock_key is rejected.
    second_client = FakePollTelegramClient([])
    second_poller = TelegramPoller(
        engine=engine,
        session_factory=factory,
        client=second_client,  # type: ignore[arg-type]
        lock_key=lock_key,
        sleep_fn=lambda _: False,
    )
    with pytest.raises(PollerAlreadyRunningError):
        second_poller.run(max_cycles=1)
    assert second_client.delete_webhook_calls == []

    # Trigger graceful shutdown while 301 is executing: finishes 301, does not run 302, unlocks!
    stop_event.set()
    allow_finish.set()
    worker.join(timeout=10)
    assert not worker.is_alive()
    assert handled == [301]
    assert first_stats[0].final_offset == 302

    # Lock is released cleanly; a third poller can immediately start from offset 302.
    third_client = FakePollTelegramClient([[tg_update(302)]])
    third_poller = TelegramPoller(
        engine=engine,
        session_factory=factory,
        client=third_client,  # type: ignore[arg-type]
        handler=lambda sf, upd, cli: handled.append(upd.update_id),
        lock_key=lock_key,
        sleep_fn=lambda _: False,
    )
    third_stats = third_poller.run(max_cycles=1)
    assert third_stats.initial_offset == 302
    assert third_stats.final_offset == 303
    assert handled == [301, 302]
