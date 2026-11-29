from pydantic import Field, field_validator, model_validator

from app.schemas.base import StrictBody


class AmountBody(StrictBody):
    amount: int = Field(gt=0)


class AdminSettlementBody(StrictBody):
    amount: int = Field(ge=0)
    discount_amount: int = Field(default=0, ge=0)
    discount_reason: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def valid_combination(self):
        self.discount_reason = self.discount_reason.strip()
        if self.amount + self.discount_amount <= 0:
            raise ValueError("payment or discount is required")
        if self.discount_amount > 0 and not self.discount_reason:
            raise ValueError("discount reason is required")
        return self


class RefundBody(AmountBody):
    reason: str = Field(min_length=1)

    @field_validator("reason")
    @classmethod
    def nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class CancelSettlementBody(StrictBody):
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class AdjustmentBody(StrictBody):
    amount: int
    note: str = Field(min_length=1)

    @field_validator("note")
    @classmethod
    def nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value
