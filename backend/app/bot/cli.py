"""CLI entry point for Hashti Telegram/Bale bot operational commands."""

import argparse
import json
import sys
import threading
from pathlib import Path

from app.bot.clients.bale import BaleBotClient, build_bale_webhook_url
from app.bot.clients.telegram import TelegramBotClient
from app.bot.dispatcher import (
    build_enabled_clients,
    cleanup_expired_bot_data,
    close_clients,
    dispatch_pending_outbox,
)
from app.bot.poller import (
    BALE_POLLER_LOCK_KEY,
    PollerAlreadyRunningError,
    TelegramPoller,
    install_shutdown_signals,
)
from app.core.config import Settings
from app.core.database import build_engine, build_session_factory
from app.services.campaign_dispatch import (
    dispatch_bot_campaign_messages,
    dispatch_sms_campaign_messages,
    reconcile_campaign_sms_statuses,
)
from app.services.event_message_dispatch import (
    dispatch_bot_event_messages,
    event_message_queue_health,
)
from app.services.kavenegar import KavenegarClient
from app.services.sms_message_dispatch import (
    dispatch_sms_event_messages,
    reconcile_sms_statuses,
)


def run_dispatch_once(settings: Settings, *, limit: int = 20) -> dict:
    engine = build_engine(settings.database_url.get_secret_value())
    clients = build_enabled_clients(settings)
    try:
        sessions = build_session_factory(engine)
        summary = dispatch_pending_outbox(
            sessions, clients=clients, limit=limit, recover_stuck=True
        )
        return {
            "recovered": summary.recovered,
            "claimed": summary.claimed,
            "sent": summary.sent,
            "skipped": summary.skipped,
            "retried": summary.retried,
            "dead": summary.dead,
        }
    finally:
        close_clients(clients)
        engine.dispose()


def run_cleanup(settings: Settings) -> dict[str, int]:
    engine = build_engine(settings.database_url.get_secret_value())
    try:
        sessions = build_session_factory(engine)
        return cleanup_expired_bot_data(sessions)
    finally:
        engine.dispose()


def run_event_message_dispatch_once(settings: Settings, *, limit: int = 20) -> dict:
    engine = build_engine(settings.database_url.get_secret_value())
    clients = build_enabled_clients(settings)
    try:
        sessions = build_session_factory(engine)
        return dispatch_bot_event_messages(
            sessions, settings=settings, clients=clients, limit=limit,
        )
    finally:
        close_clients(clients)
        engine.dispose()


def _run_event_message_loop(
    dispatch_once,
    *,
    stop_event: threading.Event,
    interval_seconds: float,
) -> None:
    if interval_seconds <= 0:
        raise ValueError("interval_seconds_must_be_positive")
    while not stop_event.is_set():
        try:
            result = dispatch_once()
            if result["claimed"] or result["recovered"]:
                print(json.dumps(result, ensure_ascii=False), flush=True)
        except Exception as error:
            # Provider credentials and message bodies must never appear in worker logs.
            print(
                f"Event message worker error: {type(error).__name__}",
                file=sys.stderr,
                flush=True,
            )
        stop_event.wait(interval_seconds)


def run_event_message_worker(
    settings: Settings, *, limit: int = 20, interval_seconds: float = 3.0,
) -> int:
    if not 1 <= limit <= 100:
        raise ValueError("limit_out_of_range")
    if interval_seconds <= 0:
        raise ValueError("interval_seconds_must_be_positive")
    stop_event = threading.Event()
    install_shutdown_signals(stop_event)
    engine = build_engine(settings.database_url.get_secret_value())
    clients = build_enabled_clients(settings)
    try:
        sessions = build_session_factory(engine)
        def _dispatch_combined() -> dict[str, int]:
            event_res = dispatch_bot_event_messages(
                sessions, settings=settings, clients=clients, limit=limit,
            )
            remaining = max(0, limit - event_res["claimed"])
            if remaining == 0:
                return event_res
            camp_res = dispatch_bot_campaign_messages(
                sessions, settings=settings, clients=clients, limit=remaining,
            )
            return {
                key: event_res.get(key, 0) + camp_res.get(key, 0)
                for key in ("recovered", "claimed", "sent", "failed", "unknown", "stale")
            }

        _run_event_message_loop(
            _dispatch_combined,
            stop_event=stop_event,
            interval_seconds=interval_seconds,
        )
        return 0
    finally:
        close_clients(clients)
        engine.dispose()


def run_event_message_worker_from_env(limit: int, interval_seconds: float) -> None:
    """Fresh child process for the development reloader."""
    run_event_message_worker(Settings(), limit=limit, interval_seconds=interval_seconds)


def run_event_message_worker_with_reload(limit: int, interval_seconds: float) -> int:
    """Restart the local worker when application Python code changes."""
    # Keep the production worker unchanged; only the local supervisor watches files.
    if not 1 <= limit <= 100:
        raise ValueError("limit_out_of_range")
    if interval_seconds <= 0:
        raise ValueError("interval_seconds_must_be_positive")
    from watchfiles import PythonFilter, run_process

    app_directory = Path(__file__).resolve().parents[1]
    run_process(
        app_directory,
        target="app.bot.cli.run_event_message_worker_from_env",
        target_type="function",
        args=(limit, interval_seconds),
        watch_filter=PythonFilter(),
    )
    return 0


def run_event_message_status(settings: Settings) -> dict:
    engine = build_engine(settings.database_url.get_secret_value())
    try:
        sessions = build_session_factory(engine)
        with sessions() as session:
            return event_message_queue_health(session)
    finally:
        engine.dispose()


def run_sms_dispatch_once(settings: Settings, *, limit: int = 20) -> dict:
    if not settings.kavenegar_enabled:
        raise ValueError("Kavenegar is not enabled")
    engine = build_engine(settings.database_url.get_secret_value())
    try:
        with KavenegarClient.from_settings(settings) as client:
            sessions = build_session_factory(engine)
            event_res = dispatch_sms_event_messages(
                sessions, settings=settings, client=client, limit=limit,
            )
            remaining = max(0, limit - event_res["claimed"])
            if remaining == 0:
                return event_res
            camp_res = dispatch_sms_campaign_messages(
                sessions, settings=settings, client=client, limit=remaining,
            )
            keys = ("recovered", "claimed", "sent", "delivered", "failed", "unknown", "stale")
            return {key: event_res.get(key, 0) + camp_res.get(key, 0) for key in keys}
    finally:
        engine.dispose()


def run_sms_status_once(settings: Settings, *, limit: int = 20) -> dict:
    if not settings.kavenegar_enabled:
        raise ValueError("Kavenegar is not enabled")
    engine = build_engine(settings.database_url.get_secret_value())
    try:
        with KavenegarClient.from_settings(settings) as client:
            sessions = build_session_factory(engine)
            event_res = reconcile_sms_statuses(
                sessions, client=client, limit=limit,
            )
            remaining = max(0, limit - event_res["checked"])
            if remaining == 0:
                return event_res
            camp_res = reconcile_campaign_sms_statuses(
                sessions, client=client, limit=remaining,
            )
            keys = ("checked", "delivered", "failed", "sent", "unchanged", "errors", "expired")
            return {key: event_res.get(key, 0) + camp_res.get(key, 0) for key in keys}
    finally:
        engine.dispose()


def run_set_bale_webhook(settings: Settings) -> dict:
    if not settings.bale_bot_enabled or settings.bale_bot_token is None:
        raise ValueError("Bale bot is not enabled in settings")
    if settings.bale_webhook_secret is None:
        raise ValueError("HASHTI_BALE_WEBHOOK_SECRET is required")
    base_url = settings.bale_webhook_base_url or settings.public_origin
    webhook_url = build_bale_webhook_url(base_url, settings.bale_webhook_secret.get_secret_value())
    with BaleBotClient.from_settings(settings) as client:
        ok = client.set_webhook(webhook_url)
    return {"ok": ok, "webhook_base_url": base_url, "mode": "path_secret"}


def run_poll_telegram(settings: Settings) -> int:
    if not settings.telegram_bot_enabled or settings.telegram_bot_token is None:
        print("Telegram bot is not enabled in settings.", file=sys.stderr)
        return 2
    stop_event = threading.Event()
    install_shutdown_signals(stop_event)
    engine = build_engine(settings.database_url.get_secret_value())
    clients = build_enabled_clients(settings)
    try:
        sessions = build_session_factory(engine)
        tg_client = clients.get("telegram")
        if not isinstance(tg_client, TelegramBotClient):
            tg_client = TelegramBotClient.from_settings(settings)
            clients = {**clients, "telegram": tg_client}
        poller = TelegramPoller(
            engine=engine,
            session_factory=sessions,
            client=tg_client,
            outbox_clients=clients,
            poll_timeout=settings.telegram_poll_timeout_seconds,
            stop_event=stop_event,
        )
        poller.run()
        return 0
    except PollerAlreadyRunningError as error:
        print(str(error), file=sys.stderr)
        return 1
    finally:
        close_clients(clients)
        engine.dispose()


def run_poll_bale(settings: Settings) -> int:
    if not settings.bale_bot_enabled or settings.bale_bot_token is None:
        print("Bale bot is not enabled in settings.", file=sys.stderr)
        return 2
    stop_event = threading.Event()
    install_shutdown_signals(stop_event)
    engine = build_engine(settings.database_url.get_secret_value())
    clients = build_enabled_clients(settings)
    try:
        sessions = build_session_factory(engine)
        bale_client = clients.get("bale")
        if not isinstance(bale_client, BaleBotClient):
            bale_client = BaleBotClient.from_settings(settings)
            clients = {**clients, "bale": bale_client}
        poller = TelegramPoller(
            engine=engine,
            session_factory=sessions,
            client=bale_client,
            outbox_clients=clients,
            poll_timeout=settings.telegram_poll_timeout_seconds,
            lock_key=BALE_POLLER_LOCK_KEY,
            stop_event=stop_event,
        )
        poller.run()
        return 0
    except PollerAlreadyRunningError as error:
        print(str(error), file=sys.stderr)
        return 1
    finally:
        close_clients(clients)
        engine.dispose()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.bot.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)

    dispatch_parser = subparsers.add_parser(
        "dispatch-once", help="Recover stuck rows and dispatch pending bot outbox messages."
    )
    dispatch_parser.add_argument("--limit", type=int, default=20)

    event_dispatch_parser = subparsers.add_parser(
        "dispatch-event-messages-once",
        help="Dispatch confirmed Telegram/Bale event messages once, without automatic retry.",
    )
    event_dispatch_parser.add_argument("--limit", type=int, default=20)
    event_worker_parser = subparsers.add_parser(
        "work-event-messages",
        help="Continuously dispatch confirmed Telegram/Bale event messages (no SMS).",
    )
    event_worker_parser.add_argument("--limit", type=int, default=20)
    event_worker_parser.add_argument("--interval-seconds", type=float, default=3.0)
    event_worker_parser.add_argument(
        "--reload", action="store_true", help="Restart on Python changes (local development only)."
    )
    sms_dispatch_parser = subparsers.add_parser(
        "dispatch-sms-once", help="Dispatch confirmed Kavenegar SMS messages once.",
    )
    sms_dispatch_parser.add_argument("--limit", type=int, default=20)
    sms_status_parser = subparsers.add_parser(
        "reconcile-sms-once", help="Poll Kavenegar delivery status without sending.",
    )
    sms_status_parser.add_argument("--limit", type=int, default=20)
    subparsers.add_parser("event-message-status", help="Read event-message queue health counts.")

    subparsers.add_parser("cleanup", help="Clean up expired bot updates, conversations and outbox.")
    subparsers.add_parser("poll-telegram", help="Run Telegram long-polling loop (RB-15).")
    subparsers.add_parser("poll-bale", help="Run Bale long-polling loop for local development.")
    subparsers.add_parser("set-bale-webhook", help="Register Bale webhook URL (RB-13/RB-14).")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings()
    if args.command == "dispatch-once":
        result = run_dispatch_once(settings, limit=args.limit)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    if args.command == "dispatch-event-messages-once":
        result = run_event_message_dispatch_once(settings, limit=args.limit)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    if args.command == "work-event-messages":
        if args.reload:
            return run_event_message_worker_with_reload(
                limit=args.limit, interval_seconds=args.interval_seconds,
            )
        return run_event_message_worker(
            settings, limit=args.limit, interval_seconds=args.interval_seconds,
        )
    if args.command == "event-message-status":
        result = run_event_message_status(settings)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    if args.command == "dispatch-sms-once":
        result = run_sms_dispatch_once(settings, limit=args.limit)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    if args.command == "reconcile-sms-once":
        result = run_sms_status_once(settings, limit=args.limit)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    if args.command == "cleanup":
        result = run_cleanup(settings)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    if args.command == "set-bale-webhook":
        result = run_set_bale_webhook(settings)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    if args.command == "poll-telegram":
        return run_poll_telegram(settings)
    if args.command == "poll-bale":
        return run_poll_bale(settings)
    print(f"Command '{args.command}' is not implemented yet.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
