from pydantic import Field

from app.schemas.base import StrictBody


class RejectBody(StrictBody):
    reason: str | None = Field(default=None, max_length=2000)
