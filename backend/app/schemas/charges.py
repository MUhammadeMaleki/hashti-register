from pydantic import Field, field_validator

from app.schemas.base import StrictBody


class OrderBody(StrictBody):
    description: str = Field(min_length=1)
    amount: int = Field(gt=0)

    @field_validator("description")
    @classmethod
    def nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class FeeBody(StrictBody):
    amount: int = Field(ge=0)
