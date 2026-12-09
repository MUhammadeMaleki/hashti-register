"""The confirmed bot-message queue is serviced continuously and safely."""

import threading
from pathlib import Path

import watchfiles
from watchfiles.run import import_string

from app.bot.cli import (
    _run_event_message_loop,
    build_parser,
    run_event_message_worker_with_reload,
)


def test_event_message_worker_keeps_polling_after_an_error(capsys):
    stop_event = threading.Event()
    calls = 0

    def dispatch_once():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("secret-value-must-not-be-logged")
        stop_event.set()
        return {"claimed": 1, "recovered": 0, "sent": 1}

    _run_event_message_loop(
        dispatch_once, stop_event=stop_event, interval_seconds=0.001,
    )

    output = capsys.readouterr()
    assert calls == 2
    assert "RuntimeError" in output.err
    assert "secret-value" not in output.err
    assert '"sent": 1' in output.out


def test_event_message_worker_command_has_bounded_batch_and_interval():
    args = build_parser().parse_args([
        "work-event-messages", "--limit", "5", "--interval-seconds", "2",
    ])
    assert args.command == "work-event-messages"
    assert args.limit == 5
    assert args.interval_seconds == 2
    assert args.reload is False


def test_event_message_worker_reload_watches_application_code(monkeypatch):
    observed = {}

    def fake_run_process(path, **kwargs):
        observed.update(path=path, **kwargs)

    monkeypatch.setattr(watchfiles, "run_process", fake_run_process)
    assert run_event_message_worker_with_reload(limit=5, interval_seconds=2) == 0
    assert Path(observed["path"]).name == "app"
    assert observed["target"] == "app.bot.cli.run_event_message_worker_from_env"
    assert callable(import_string(observed["target"]))
    assert observed["target_type"] == "function"
    assert observed["args"] == (5, 2)
    assert isinstance(observed["watch_filter"], watchfiles.PythonFilter)
    assert build_parser().parse_args(["work-event-messages", "--reload"]).reload is True
