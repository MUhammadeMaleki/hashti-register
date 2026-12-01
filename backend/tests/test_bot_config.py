import pytest
from pydantic import ValidationError

from app.core.config import Settings


def make_settings(**overrides: object) -> Settings:
    return Settings(
        _env_file=None,
        database_url="postgresql+psycopg://unused@127.0.0.1:1/unused",
        **overrides,
    )


def test_bot_integrations_are_disabled_by_default():
    settings = make_settings()

    assert settings.telegram_bot_enabled is False
    assert settings.bale_bot_enabled is False
    assert settings.telegram_poll_timeout_seconds == 30
    assert settings.telegram_bot_token is None
    assert settings.bale_webhook_secret is None


def test_enabled_telegram_requires_token():
    with pytest.raises(ValidationError, match="HASHTI_TELEGRAM_BOT_TOKEN"):
        make_settings(telegram_bot_enabled=True)


def test_enabled_bale_requires_webhook_secret():
    with pytest.raises(ValidationError, match="HASHTI_BALE_WEBHOOK_SECRET"):
        make_settings(
            bale_bot_enabled=True,
            bale_bot_token="test-token",
            bale_bot_username="test_bot",
        )


def test_valid_bot_configuration_and_origin_normalization():
    settings = make_settings(
        telegram_bot_enabled=True,
        telegram_bot_token="telegram-token",
        telegram_bot_username="@hashti_test_bot",
        telegram_proxy_url="http://127.0.0.1:8080",
        bale_bot_enabled=True,
        bale_bot_token="bale-token",
        bale_bot_username="hashti_test_bot",
        bale_webhook_secret="s" * 32,
        bale_webhook_base_url="https://bale.example.com/",
    )

    assert settings.telegram_bot_username == "hashti_test_bot"
    assert settings.telegram_proxy_url is not None
    assert settings.telegram_proxy_url.get_secret_value() == "http://127.0.0.1:8080"
    assert settings.bale_webhook_base_url == "https://bale.example.com"


@pytest.mark.parametrize("proxy_url", ["socks5://127.0.0.1:1080", "not-a-url"])
def test_telegram_proxy_only_accepts_http_urls(proxy_url: str):
    with pytest.raises(ValidationError, match="HASHTI_TELEGRAM_PROXY_URL"):
        make_settings(telegram_proxy_url=proxy_url)


def test_bale_webhook_secret_requires_32_characters():
    with pytest.raises(ValidationError, match="at least 32 characters"):
        make_settings(bale_webhook_secret="short")
