"""Pydantic schemas for campaign audience filtering, previews, and retries."""

from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.base import StrictBody

CampaignKind = Literal["event_invite", "general"]
CampaignChannel = Literal["telegram", "bale", "sms"]
AttendanceHistoryFilter = Literal["all", "any", "none"]
FinanceFilter = Literal["all", "debtor", "has_credit"]
ChannelFilter = Literal["all", "telegram", "bale", "any_bot", "sms_only"]
AudienceSelectMode = Literal["channel", "smart"]


class AudienceFilterBody(StrictBody):
    q: str = Field(default="", max_length=200)
    interest_tag_ids: list[int] = Field(default_factory=list, max_length=50)
    attended_event_ids: list[int] = Field(default_factory=list, max_length=50)
    attendance_history: AttendanceHistoryFilter = "all"
    finance_filter: FinanceFilter = "all"
    channel_filter: ChannelFilter = "all"
    age_min: int | None = Field(default=None, ge=0, le=130)
    age_max: int | None = Field(default=None, ge=0, le=130)
    gender: str | None = Field(default=None, max_length=30)
    target_event_id: int | None = Field(default=None, ge=1)
    exclude_registered: bool = True

    @field_validator("interest_tag_ids", "attended_event_ids")
    @classmethod
    def positive_unique_ids(cls, value: list[int]) -> list[int]:
        cleaned: list[int] = []
        seen: set[int] = set()
        for item in value:
            if item < 1:
                raise ValueError("id_must_be_positive")
            if item not in seen:
                seen.add(item)
                cleaned.append(item)
        return cleaned


class AudienceSelectRequest(AudienceFilterBody):
    mode: AudienceSelectMode = "channel"
    channel: CampaignChannel | None = None

    @model_validator(mode="after")
    def require_channel_for_channel_mode(self) -> "AudienceSelectRequest":
        if self.mode == "channel" and self.channel is None:
            raise ValueError("channel_required")
        return self


class CampaignSelection(StrictBody):
    guest_id: int = Field(ge=1)
    channel: CampaignChannel


class CampaignPreviewRequest(StrictBody):
    title: str = Field(min_length=1, max_length=160)
    kind: CampaignKind
    target_event_id: int | None = Field(default=None, ge=1)
    include_poster: bool = False
    include_register_buttons: bool = True
    message_template: str = Field(min_length=1, max_length=3500)
    sms_template: str | None = Field(default=None, max_length=900)
    audience_filter: dict = Field(default_factory=dict)
    selections: list[CampaignSelection] = Field(min_length=1, max_length=3000)
    source_campaign_id: int | None = Field(default=None, ge=1)

    @field_validator("title", "message_template")
    @classmethod
    def non_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("blank_text")
        return stripped

    @field_validator("sms_template")
    @classmethod
    def optional_sms_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def validate_kind_fields(self) -> "CampaignPreviewRequest":
        if self.kind == "event_invite" and self.target_event_id is None:
            raise ValueError("target_event_required")
        if self.kind == "general":
            if self.target_event_id is not None:
                raise ValueError("target_event_not_allowed")
            if self.include_poster:
                raise ValueError("poster_only_for_event_invite")
        return self


class CampaignRetryRequest(StrictBody):
    delivery_ids: list[int] = Field(min_length=1, max_length=1000)
    acknowledge_unknown: bool = False

    @field_validator("delivery_ids")
    @classmethod
    def positive_unique_delivery_ids(cls, value: list[int]) -> list[int]:
        cleaned: list[int] = []
        seen: set[int] = set()
        for item in value:
            if item < 1:
                raise ValueError("id_must_be_positive")
            if item not in seen:
                seen.add(item)
                cleaned.append(item)
        return cleaned
