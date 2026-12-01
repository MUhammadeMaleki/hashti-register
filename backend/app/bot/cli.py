"""CLI entry point for Hashti Telegram/Bale bot operational commands."""

import argparse
import json
import sys
import threading

from app.bot.clients.bale import BaleBotClient, build_bale_webhook_url
from app.bot.clients.telegram import TelegramBotClient
from app.bot.dispatcher import (
    build_enabled_clients,
    cleanup_expired_bot_data,
    close_clients,
    dispatch_pending_outbox,
)
from app.bot.poller import PollerAlreadyRunningError, TelegramPoller, install_shutdown_signals
from app.core.config import Settings
from app.core.database import build_engine, build_session_factory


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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.bot.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)

    dispatch_parser = subparsers.add_parser(
        "dispatch-once", help="Recover stuck rows and dispatch pending bot outbox messages."
    )
    dispatch_parser.add_argument("--limit", type=int, default=20)

    subparsers.add_parser("cleanup", help="Clean up expired bot updates, conversations and outbox.")
    subparsers.add_parser("poll-telegram", help="Run Telegram long-polling loop (RB-15).")
    subparsers.add_parser("set-bale-webhook", help="Register Bale webhook URL (RB-13/RB-14).")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings()
    if args.command == "dispatch-once":
        result = run_dispatch_once(settings, limit=args.limit)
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
    print(f"Command '{args.command}' is not implemented yet.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
