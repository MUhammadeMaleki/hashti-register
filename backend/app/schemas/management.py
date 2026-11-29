from pydantic import Field, SecretStr, field_validator

from app.schemas.base import StrictBody


class CreateSecretary(StrictBody):
    username: str = Field(min_length=1, max_length=100)
    full_name: str = Field(min_length=1, max_length=200)
    password: SecretStr

    @field_validator("username", "full_name")
    @classmethod
    def nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class UpdateSecretary(StrictBody):
    username: str | None = Field(default=None, min_length=1, max_length=100)
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    is_active: bool | None = None
    new_password: SecretStr | None = None

    @field_validator("username", "full_name")
    @classmethod
    def nonblank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class SettingsPatch(StrictBody):
    organization_name: str | None = Field(default=None, max_length=200)
    card_number: str | None = Field(default=None, max_length=32)
    account_holder: str | None = Field(default=None, max_length=200)
    telegram_support_id: str | None = Field(default=None, max_length=200)
    telegram_support_link: str | None = Field(default=None, max_length=500)
    bale_support_id: str | None = Field(default=None, max_length=200)
    bale_support_link: str | None = Field(default=None, max_length=500)
    support_phone: str | None = Field(default=None, max_length=32)
    default_debt_ceiling: int | None = Field(default=None, ge=0)
    event_display_settings: dict | None = None
