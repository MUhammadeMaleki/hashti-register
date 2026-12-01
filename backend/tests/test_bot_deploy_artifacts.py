import configparser
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEPLOY_DIR = REPO_ROOT / "deploy"

TOKEN_PATTERN = re.compile(r"\b\d{8,}:[A-Za-z0-9_-]{20,}\b")


def _parse_unit(name: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # preserve exact systemd directive casing
    content = (DEPLOY_DIR / name).read_text(encoding="utf-8")
    parser.read_string(content, source=name)
    return parser


def test_bot_systemd_units_and_timers_syntax_and_hardening():
    poller = _parse_unit("hashti-telegram-poller.service")
    assert poller["Service"]["Type"] == "simple"
    assert poller["Service"]["User"] == "hashti"
    assert poller["Service"]["Group"] == "hashti"
    assert poller["Service"]["EnvironmentFile"] == "/etc/hashti/hashti.env"
    assert poller["Service"]["ExecStart"].endswith("-m app.bot.cli poll-telegram")
    assert poller["Service"]["Restart"] == "always"
    assert poller["Service"]["RestartSec"] == "5"
    assert poller["Service"]["NoNewPrivileges"] == "true"
    assert poller["Service"]["ProtectSystem"] == "strict"
    assert poller["Service"]["ReadWritePaths"] == "/var/lib/hashti/uploads"
    assert poller["Install"]["WantedBy"] == "multi-user.target"

    dispatch_svc = _parse_unit("hashti-bot-dispatch.service")
    assert dispatch_svc["Service"]["Type"] == "oneshot"
    assert dispatch_svc["Service"]["User"] == "hashti"
    assert dispatch_svc["Service"]["EnvironmentFile"] == "/etc/hashti/hashti.env"
    assert dispatch_svc["Service"]["ExecStart"].endswith("-m app.bot.cli dispatch-once")
    assert dispatch_svc["Service"]["ProtectSystem"] == "strict"

    dispatch_timer = _parse_unit("hashti-bot-dispatch.timer")
    assert dispatch_timer["Timer"]["OnUnitActiveSec"] == "1min"
    assert dispatch_timer["Timer"]["Unit"] == "hashti-bot-dispatch.service"
    assert dispatch_timer["Install"]["WantedBy"] == "timers.target"

    cleanup_svc = _parse_unit("hashti-bot-cleanup.service")
    assert cleanup_svc["Service"]["Type"] == "oneshot"
    assert cleanup_svc["Service"]["User"] == "hashti"
    assert cleanup_svc["Service"]["EnvironmentFile"] == "/etc/hashti/hashti.env"
    assert cleanup_svc["Service"]["ExecStart"].endswith("-m app.bot.cli cleanup")
    assert cleanup_svc["Service"]["ProtectSystem"] == "strict"

    cleanup_timer = _parse_unit("hashti-bot-cleanup.timer")
    assert "OnCalendar" in cleanup_timer["Timer"]
    assert cleanup_timer["Timer"]["Persistent"] == "true"
    assert cleanup_timer["Timer"]["Unit"] == "hashti-bot-cleanup.service"
    assert cleanup_timer["Install"]["WantedBy"] == "timers.target"


def test_nginx_example_bale_webhook_protection_and_balanced_syntax():
    text = (DEPLOY_DIR / "nginx.conf.example").read_text(encoding="utf-8")

    # Verify balanced braces across the entire config.
    depth = 0
    for ch in text:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            assert depth >= 0, "Unexpected closing brace in nginx.conf.example"
    assert depth == 0, "Unclosed brace in nginx.conf.example"

    assert "zone=hashti_bot_webhook:10m" in text
    bale_idx = text.index("location ^~ /api/bot/webhooks/bale/")
    api_idx = text.index("location /api/")
    assert bale_idx < api_idx

    bale_block = text[bale_idx : text.index("}", bale_idx) + 1]
    assert "access_log off;" in bale_block
    assert "limit_req zone=hashti_bot_webhook" in bale_block
    assert "client_max_body_size 1m;" in bale_block
    assert "proxy_read_timeout 30s;" in bale_block


def test_deploy_env_and_docs_have_all_bot_keys_and_zero_secrets():
    env_text = (DEPLOY_DIR / "env.example").read_text(encoding="utf-8")
    required_keys = [
        "HASHTI_TELEGRAM_BOT_ENABLED=false",
        "HASHTI_TELEGRAM_BOT_TOKEN=",
        "HASHTI_TELEGRAM_BOT_USERNAME=",
        "HASHTI_TELEGRAM_PROXY_URL=",
        "HASHTI_TELEGRAM_POLL_TIMEOUT_SECONDS=30",
        "HASHTI_BALE_BOT_ENABLED=false",
        "HASHTI_BALE_BOT_TOKEN=",
        "HASHTI_BALE_BOT_USERNAME=",
        "HASHTI_BALE_WEBHOOK_SECRET=",
        "HASHTI_BALE_WEBHOOK_BASE_URL=",
    ]
    for key in required_keys:
        assert key in env_text

    # Ensure zero real bot tokens and Unix LF endings across deploy/ configs & scripts.
    for path in DEPLOY_DIR.iterdir():
        if path.is_file():
            raw = path.read_bytes()
            if path.suffix in {".service", ".timer", ".sh", ".example"}:
                assert b"\r\n" not in raw, f"CRLF line endings found in {path.name}"
            content = raw.decode("utf-8")
            assert not TOKEN_PATTERN.search(content), f"Possible bot token found in {path.name}"

    readme = (DEPLOY_DIR / "README.md").read_text(encoding="utf-8")
    for expected in (
        "hashti-telegram-poller.service",
        "hashti-bot-dispatch.timer",
        "hashti-bot-cleanup.timer",
        "set-bale-webhook",
        "access_log off;",
    ):
        assert expected in readme

    update_sh = (DEPLOY_DIR / "update-release-ubuntu-22.04.sh").read_text(encoding="utf-8")
    assert "hashti-telegram-poller.service" in update_sh
    lines = [line.strip() for line in update_sh.splitlines()]
    assert sum(line.startswith("if ") for line in lines) == sum(line == "fi" for line in lines)
