from uuid import UUID

from pydantic import Field

from app.schemas.base import StrictBody


class Member(StrictBody):
    first_name: str = ""
    last_name: str = ""
    phone: str = ""


class GroupBody(StrictBody):
    members: list[Member] = Field(min_length=1, max_length=20)


class WebRegistrationBody(StrictBody):
    request_id: UUID
    companions: list[Member] = Field(default_factory=list, max_length=19)
    campaign_id: int | None = Field(default=None, gt=0)


class AdminRegistration(StrictBody):
    guest_id: int | None = Field(default=None, gt=0)
    first_name: str | None = None
    last_name: str | None = None
    phone: str | None = None
