from datetime import date, time
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.base import StrictBody


class LocationBody(StrictBody):
    title: str = Field(min_length=1, max_length=200)
    address: str = Field(min_length=1)
    map_link: str | None = None

    @field_validator("title", "address")
    @classmethod
    def nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class EventFields(StrictBody):
    event_number: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    event_date: date | None = None
    start_time: time | None = None
    time_text: str | None = Field(default=None, max_length=200)
    time_mode: Literal["exact", "approximate", "tba"] = "tba"
    location_id: int | None = None
    location_mode: Literal["exact", "approximate", "tba"] = "tba"
    location_text: str | None = None
    hosts: str | None = None
    entry_fee: int = Field(default=0, ge=0)
    capacity: int | None = Field(default=None, ge=0)
    public_note: str | None = None
    registration_status: Literal["open", "closed"] = "closed"

    @field_validator("title")
    @classmethod
    def title_nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class CreateEvent(EventFields):
    secretary_ids: list[int] = Field(default_factory=list)


class UpdateEvent(StrictBody):
    event_number: int | None = Field(default=None, gt=0)
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    event_date: date | None = None
    start_time: time | None = None
    time_text: str | None = Field(default=None, max_length=200)
    time_mode: Literal["exact", "approximate", "tba"] | None = None
    location_id: int | None = None
    location_mode: Literal["exact", "approximate", "tba"] | None = None
    location_text: str | None = None
    hosts: str | None = None
    entry_fee: int | None = Field(default=None, ge=0)
    capacity: int | None = Field(default=None, ge=0)
    public_note: str | None = None
    registration_status: Literal["open", "closed"] | None = None

    @field_validator("title")
    @classmethod
    def title_nonblank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("must not be blank")
        return value.strip() if value is not None else None


class SecretariesBody(StrictBody):
    user_ids: list[int] = Field(min_length=1)


EVENT_FIELDS = set(EventFields.model_fields)
NON_NULLABLE = {
    "event_number",
    "title",
    "time_mode",
    "location_mode",
    "entry_fee",
    "registration_status",
}
