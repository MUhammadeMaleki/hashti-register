from pydantic import Field, SecretStr

from app.schemas.base import StrictBody


class AdminLogin(StrictBody):
    username: str = Field(min_length=1, max_length=100)
    password: SecretStr


class GuestLogin(StrictBody):
    phone: str = Field(min_length=10, max_length=32)
    password: SecretStr


class GuestRegister(GuestLogin):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)


class ChangePassword(StrictBody):
    new_password: SecretStr
    current_password: SecretStr | None = None
