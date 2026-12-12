from pathlib import Path
from typing import Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="HASHTI_",
        env_file=BACKEND_DIR / ".env",
        extra="ignore",
        hide_input_in_errors=True,
    )

    environment: str = "development"
    database_url: SecretStr
    test_database_url: SecretStr | None = None
    auth_secret: SecretStr | None = None
    public_origin: str = "http://127.0.0.1:3000"
    argon2_time_cost: int = Field(default=3, ge=1, le=10)
    argon2_memory_cost: int = Field(default=65536, ge=8192)
    argon2_parallelism: int = Field(default=4, ge=1, le=16)
    login_max_failures: int = Field(default=5, ge=1)
    login_lock_minutes: int = Field(default=15, ge=1)
    telegram_bot_enabled: bool = False
    telegram_bot_token: SecretStr | None = None
    telegram_bot_username: str | None = None
    telegram_proxy_url: SecretStr | None = None
    telegram_poll_timeout_seconds: int = Field(default=30, ge=1, le=50)
    bale_bot_enabled: bool = False
    bale_bot_token: SecretStr | None = None
    bale_bot_username: str | None = None
    bale_webhook_secret: SecretStr | None = None
    bale_webhook_base_url: str | None = None
    kavenegar_enabled: bool = False
    kavenegar_api_key: SecretStr | None = None
    kavenegar_sender: str | None = None
    otp_enabled: bool = False
    otp_secret: SecretStr | None = None
    kavenegar_otp_template: str | None = None

    @field_validator("database_url", "test_database_url")
    @classmethod
    def require_postgresql(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None:
            try:
                url = make_url(value.get_secret_value())
                valid = url.drivername == "postgresql+psycopg" and bool(url.database)
            except Exception:
                valid = False
            if not valid:
                raise ValueError("A postgresql+psycopg URL with a database name is required")
        return value

    @field_validator("otp_secret", mode="before")
    @classmethod
    def blank_otp_secret_to_none(cls, value: str | None) -> str | None:
        return value or None

    @field_validator("auth_secret", "otp_secret")
    @classmethod
    def require_random_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None:
            secret = value.get_secret_value()
            if len(secret) != 64 or any(
                character not in "0123456789abcdefABCDEF" for character in secret
            ):
                raise ValueError("Auth and OTP secrets must be 64 random hex characters")
        return value

    @field_validator(
        "telegram_bot_token",
        "bale_bot_token",
        "bale_webhook_secret",
        "kavenegar_api_key",
    )
    @classmethod
    def empty_bot_secret_to_none(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and not value.get_secret_value():
            return None
        return value

    @field_validator("bale_webhook_secret")
    @classmethod
    def require_webhook_secret_length(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < 32:
            raise ValueError("HASHTI_BALE_WEBHOOK_SECRET must contain at least 32 characters")
        return value

    @field_validator("telegram_bot_username", "bale_bot_username")
    @classmethod
    def normalize_bot_username(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip().lstrip("@") or None

    @field_validator("kavenegar_sender")
    @classmethod
    def normalize_kavenegar_sender(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @field_validator("kavenegar_otp_template")
    @classmethod
    def normalize_otp_template(cls, value: str | None) -> str | None:
        import re

        if value is None or not value.strip():
            return None
        template = value.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", template):
            raise ValueError("Invalid Kavenegar OTP template name")
        return template

    @field_validator("telegram_proxy_url")
    @classmethod
    def require_http_proxy(cls, value: SecretStr | None) -> SecretStr | None:
        from urllib.parse import urlparse

        if value is None or not value.get_secret_value():
            return None
        parsed = urlparse(value.get_secret_value())
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("HASHTI_TELEGRAM_PROXY_URL must be an HTTP(S) proxy URL")
        return value

    @field_validator("public_origin", "bale_webhook_base_url")
    @classmethod
    def require_origin(cls, value: str | None) -> str | None:
        from urllib.parse import urlparse

        if value is None:
            return None
        parsed = urlparse(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Webhook and public URLs must be single HTTP(S) origins")
        return value.rstrip("/")

    @model_validator(mode="after")
    def require_production_https(self) -> Self:
        if self.environment != "development" and not self.public_origin.startswith("https://"):
            raise ValueError("HTTPS origin is required outside development")
        if (
            self.environment != "development"
            and self.bale_webhook_base_url is not None
            and not self.bale_webhook_base_url.startswith("https://")
        ):
            raise ValueError("HTTPS Bale webhook origin is required outside development")
        return self

    @model_validator(mode="after")
    def require_enabled_bot_credentials(self) -> Self:
        if self.telegram_bot_enabled:
            if self.telegram_bot_token is None:
                raise ValueError("HASHTI_TELEGRAM_BOT_TOKEN is required when Telegram is enabled")
            if self.telegram_bot_username is None:
                raise ValueError(
                    "HASHTI_TELEGRAM_BOT_USERNAME is required when Telegram is enabled"
                )
        if self.bale_bot_enabled:
            if self.bale_bot_token is None:
                raise ValueError("HASHTI_BALE_BOT_TOKEN is required when Bale is enabled")
            if self.bale_bot_username is None:
                raise ValueError("HASHTI_BALE_BOT_USERNAME is required when Bale is enabled")
            if self.bale_webhook_secret is None:
                raise ValueError("HASHTI_BALE_WEBHOOK_SECRET is required when Bale is enabled")
        if self.kavenegar_enabled and self.kavenegar_api_key is None:
            raise ValueError("HASHTI_KAVENEGAR_API_KEY is required when Kavenegar is enabled")
        if self.otp_enabled and (
            self.kavenegar_api_key is None
            or self.otp_secret is None
            or self.kavenegar_otp_template is None
        ):
            raise ValueError("OTP requires API key, independent secret and approved template")
        if (
            self.otp_enabled
            and self.auth_secret is not None
            and (
                self.otp_secret.get_secret_value().lower()
                == self.auth_secret.get_secret_value().lower()
            )
        ):
            raise ValueError("OTP secret must differ from auth secret")
        return self
