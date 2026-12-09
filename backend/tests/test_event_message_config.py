import pytest
from pydantic import ValidationError

from app.core.config import Settings


def make_settings(**overrides: object) -> Settings:
    return Settings(
        _env_file=None,
        database_url="postgresql+psycopg://unused@127.0.0.1:1/unused",
        **overrides,
    )


def test_sms_is_disabled_without_credentials_by_default():
    settings = make_settings()
    assert settings.kavenegar_enabled is False
    assert settings.kavenegar_api_key is None
    assert settings.kavenegar_sender is None


def test_enabled_sms_requires_api_key():
    with pytest.raises(ValidationError, match="HASHTI_KAVENEGAR_API_KEY"):
        make_settings(kavenegar_enabled=True, kavenegar_api_key="")


def test_sms_key_is_secret_and_sender_can_use_provider_default():
    settings = make_settings(
        kavenegar_enabled=True, kavenegar_api_key="test-key", kavenegar_sender="  "
    )
    assert settings.kavenegar_api_key is not None
    assert settings.kavenegar_api_key.get_secret_value() == "test-key"
    assert "test-key" not in repr(settings)
    assert settings.kavenegar_sender is None
