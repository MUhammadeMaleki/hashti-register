"""Bounded, safe content shapes for post-event publishing."""

from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator

from app.schemas.base import StrictBody


def optional_web_url(value: str | None, *, youtube: bool = False, mp3: bool = False) -> str | None:
    value = value.strip() if value else ""
    if not value:
        return None
    parsed = urlsplit(value)
    host = (parsed.hostname or "").lower()
    local = host in {"localhost", "127.0.0.1"}
    if (parsed.scheme != "https" and not (local and parsed.scheme == "http")) or not host:
        raise ValueError("invalid_url")
    if parsed.username or parsed.password or any(char.isspace() for char in value):
        raise ValueError("invalid_url")
    if youtube and host not in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}:
        raise ValueError("invalid_youtube_url")
    if mp3 and not parsed.path.lower().endswith(".mp3"):
        raise ValueError("invalid_mp3_url")
    return value


class ReportSpan(StrictBody):
    text: str = Field(min_length=1, max_length=5000)
    marks: list[Literal["bold", "highlight"]] = Field(default_factory=list, max_length=2)

    @field_validator("marks")
    @classmethod
    def unique_marks(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("duplicate_marks")
        return value


class ReportBlock(StrictBody):
    type: Literal["paragraph", "heading", "quote"]
    content: list[ReportSpan] = Field(min_length=1, max_length=100)

    @field_validator("content")
    @classmethod
    def nonblank_block(cls, value: list[ReportSpan]) -> list[ReportSpan]:
        if not any(span.text.strip() for span in value):
            raise ValueError("empty_block")
        return value


class ReportDocument(StrictBody):
    blocks: list[ReportBlock] = Field(default_factory=list, max_length=200)

    @field_validator("blocks")
    @classmethod
    def bounded_text(cls, value: list[ReportBlock]) -> list[ReportBlock]:
        if sum(len(span.text) for block in value for span in block.content) > 50000:
            raise ValueError("report_too_long")
        return value


class ReportUpdate(StrictBody):
    title: str | None = Field(default=None, max_length=255)
    document: ReportDocument | None = None
    audio_url: str | None = Field(default=None, max_length=2048)

    @field_validator("title")
    @classmethod
    def title_or_none(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @field_validator("audio_url")
    @classmethod
    def audio_or_none(cls, value: str | None) -> str | None:
        return optional_web_url(value, mp3=True)


EXECUTIVE_REPORT_KEYS = (
    "media_execution",
    "media_playback",
    "participants_quality",
    "conversation_quality",
    "cafe_quality",
    "facilitation_quality",
)
LEGACY_EXECUTIVE_QUALITY_MAP = {
    "desirable": "good",
    "undesirable": "bad",
}
ExecutiveQuality = Literal["very_good", "good", "average", "bad", "very_bad"]


class ExecutiveReportItem(StrictBody):
    text: str = Field(default="", max_length=5000)
    quality: ExecutiveQuality | None = None

    @field_validator("text")
    @classmethod
    def trim_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("quality", mode="before")
    @classmethod
    def map_legacy_quality(cls, value: object) -> object:
        if isinstance(value, str):
            return LEGACY_EXECUTIVE_QUALITY_MAP.get(value, value)
        return value


class ExecutiveReportUpdate(StrictBody):
    media_execution: ExecutiveReportItem
    media_playback: ExecutiveReportItem
    participants_quality: ExecutiveReportItem
    conversation_quality: ExecutiveReportItem
    cafe_quality: ExecutiveReportItem
    facilitation_quality: ExecutiveReportItem = Field(default_factory=ExecutiveReportItem)


class VideoUpdate(StrictBody):
    title: str | None = Field(default=None, max_length=255)
    summary: str | None = Field(default=None, max_length=2000)
    duration_seconds: int | None = Field(default=None, ge=0, le=864000)
    url: str | None = Field(default=None, max_length=2048)

    @field_validator("title", "summary")
    @classmethod
    def trim_or_none(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @field_validator("url")
    @classmethod
    def video_url(cls, value: str | None) -> str | None:
        return optional_web_url(value, youtube=True)


class RelatedCreate(StrictBody):
    title: str = Field(min_length=1, max_length=255)
    summary: str | None = Field(default=None, max_length=2000)
    url: str = Field(min_length=1, max_length=2048)

    @field_validator("title")
    @classmethod
    def required_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("required_title")
        return value

    @field_validator("summary")
    @classmethod
    def summary_or_none(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @field_validator("url")
    @classmethod
    def related_url(cls, value: str) -> str:
        result = optional_web_url(value)
        if result is None:
            raise ValueError("required_url")
        return result


class RelatedUpdate(StrictBody):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    summary: str | None = Field(default=None, max_length=2000)
    url: str | None = Field(default=None, min_length=1, max_length=2048)

    @field_validator("title")
    @classmethod
    def required_title(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("required_title")
        return value.strip() if value is not None else None

    @field_validator("summary")
    @classmethod
    def summary_or_none(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @field_validator("url")
    @classmethod
    def related_url(cls, value: str | None) -> str | None:
        if value is not None and optional_web_url(value) is None:
            raise ValueError("required_url")
        return optional_web_url(value)
