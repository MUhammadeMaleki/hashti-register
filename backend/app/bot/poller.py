"""Single-instance sequential Telegram Long Polling loop with advisory lock and safe offset."""

import logging
import signal
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.bot.clients.bale import BaleBotClient
from app.bot.clients.base import BotDeliveryClient, BotDeliveryError
from app.bot.clients.telegram import TelegramBotClient
from app.bot.dispatcher import dispatch_pending_outbox
from app.bot.router import UpdateHandler, UpdateResult, process_update
from app.repositories import bot as bot_repo

logger = logging.getLogger(__name__)

TELEGRAM_POLLER_LOCK_KEY = 482917364501928374
BALE_POLLER_LOCK_KEY = 482917364501928375
POLL_BACKOFF_SECONDS: tuple[int, ...] = (2, 5, 15, 30)
TELEGRAM_BOT_COMMANDS: list[dict[str, str]] = [
    {"command": "start", "description": "شروع مجدد و نمایش منوی اصلی"},
    {"command": "hashti", "description": "مشاهدهٔ هشتی‌های آینده"},
    {"command": "pay", "description": "پرداخت هشتی‌ها"},
    {"command": "topup", "description": "شارژ مستقل کیف پول"},
    {"command": "wallet", "description": "وضعیت مالی و تسویه"},
    {"command": "link", "description": "اتصال حساب"},
    {"command": "unlink", "description": "مدیریت اتصال حساب"},
    {"command": "help", "description": "راهنما و پشتیبانی"},
    {"command": "cancel", "description": "انصراف و بازگشت به منو"},
]
FINAL_UPDATE_RESULTS = {
    UpdateResult.PROCESSED,
    UpdateResult.FAILED_PERMANENT,
    UpdateResult.DUPLICATE_FINAL,
}


class PollerAlreadyRunningError(RuntimeError):
    """Raised when another Telegram poller instance already holds the advisory lock."""


@dataclass
class PollerStats:
    initial_offset: int = 0
    final_offset: int = 0
    reclaimed_on_startup: int = 0
    processed_count: int = 0
    backoff_sleeps: list[int] | None = None

    def __post_init__(self) -> None:
        if self.backoff_sleeps is None:
            self.backoff_sleeps = []


class TelegramPoller:
    def __init__(
        self,
        *,
        engine: Engine,
        session_factory: sessionmaker[Session],
        client: TelegramBotClient | BaleBotClient,
        outbox_clients: Mapping[str, BotDeliveryClient] | None = None,
        handler: UpdateHandler | None = None,
        poll_timeout: int = 30,
        lock_key: int = TELEGRAM_POLLER_LOCK_KEY,
        stop_event: threading.Event | None = None,
        sleep_fn: Callable[[float], bool | None] | None = None,
        now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._engine = engine
        self._session_factory = session_factory
        self._client = client
        self._outbox_clients = outbox_clients or {client.platform: client}
        self._handler = handler
        self._poll_timeout = poll_timeout
        self._lock_key = lock_key
        self.stop_event = stop_event or threading.Event()
        self._sleep_fn = sleep_fn or self.stop_event.wait
        self._now_fn = now_fn

    def _acquire_advisory_lock(self):
        connection = self._engine.connect().execution_options(isolation_level="AUTOCOMMIT")
        acquired = bool(
            connection.execute(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": self._lock_key}
            ).scalar()
        )
        if not acquired:
            connection.close()
            raise PollerAlreadyRunningError(
                f"Another {self._client.platform} poller already holds the lock"
            )
        return connection

    def _release_advisory_lock(self, connection) -> None:
        try:
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": self._lock_key})
        except Exception:
            logger.exception("Failed to explicitly unlock bot poller advisory lock")
        finally:
            connection.close()

    def _backoff(self, error_streak: int, stats: PollerStats) -> None:
        delay = POLL_BACKOFF_SECONDS[min(error_streak, len(POLL_BACKOFF_SECONDS) - 1)]
        assert stats.backoff_sleeps is not None
        stats.backoff_sleeps.append(delay)
        self._sleep_fn(delay)

    def _dispatch_outbox_safely(self) -> None:
        try:
            dispatch_pending_outbox(
                self._session_factory,
                clients=self._outbox_clients,
                limit=20,
                recover_stuck=False,
                now_fn=self._now_fn,
            )
        except Exception:
            logger.exception("Post-update outbox dispatch failed in bot poller")

    def run(self, *, max_cycles: int | None = None) -> PollerStats:
        stats = PollerStats()
        lock_conn = self._acquire_advisory_lock()
        try:
            # 1. Clean webhook state, register command menu (best-effort), and prepare offset.
            if self._client.platform == "telegram":
                self._client.delete_webhook(drop_pending_updates=False)
            else:
                self._client.delete_webhook()
            set_commands = getattr(self._client, "set_my_commands", None)
            if self._client.platform == "telegram" and callable(set_commands):
                try:
                    set_commands(TELEGRAM_BOT_COMMANDS)
                except Exception:
                    logger.warning("Could not register Telegram bot commands", exc_info=True)
            now = self._now_fn()
            with self._session_factory() as session, session.begin():
                stats.reclaimed_on_startup = bot_repo.mark_platform_processing_reclaimable(
                    session, platform=self._client.platform, now=now
                )
                offset = bot_repo.initial_platform_poll_offset(
                    session, platform=self._client.platform
                )
            stats.initial_offset = offset
            stats.final_offset = offset

            error_streak = 0
            cycles = 0
            while not self.stop_event.is_set():
                if max_cycles is not None and cycles >= max_cycles:
                    break
                cycles += 1

                try:
                    updates = self._client.get_updates(
                        offset=offset,
                        timeout=self._poll_timeout,
                        allowed_updates=("message", "callback_query"),
                    )
                except (BotDeliveryError, Exception):
                    logger.exception("Bot getUpdates failed; backing off")
                    self._backoff(error_streak, stats)
                    error_streak += 1
                    continue

                batch_stalled = False
                for raw_update in updates:
                    update_id = (
                        raw_update.get("update_id") if isinstance(raw_update, dict) else None
                    )
                    result = process_update(
                        self._session_factory,
                        platform=self._client.platform,
                        raw_update=raw_update,
                        client=self._client,
                        handler=self._handler,
                        now_fn=self._now_fn,
                    )
                    if result in FINAL_UPDATE_RESULTS:
                        error_streak = 0
                        if isinstance(update_id, int) and not isinstance(update_id, bool):
                            offset = max(offset, update_id + 1)
                            stats.final_offset = offset
                        stats.processed_count += 1
                        self._dispatch_outbox_safely()
                    else:
                        # IN_PROGRESS or TRANSIENT_ERROR: do NOT advance offset; halt batch & retry.
                        batch_stalled = True
                        self._backoff(error_streak, stats)
                        error_streak += 1
                        break

                    if self.stop_event.is_set():
                        break

                if not updates and not batch_stalled:
                    error_streak = 0

            stats.final_offset = offset
            return stats
        finally:
            self._release_advisory_lock(lock_conn)


def install_shutdown_signals(stop_event: threading.Event) -> None:
    def _handle_signal(signum, frame) -> None:
        _ = (signum, frame)
        logger.info("Shutdown signal received; stopping bot poller after current update")
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _handle_signal)
        except (ValueError, OSError):
            pass
