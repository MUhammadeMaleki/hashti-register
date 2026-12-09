"""Input validation for event survey links."""

import ipaddress
import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class SurveyLinkPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    survey_url: str | None

    @field_validator("survey_url")
    @classmethod
    def validate_survey_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        url = value.strip()
        if not url:
            return None
        if len(url) > 2048 or any(char.isspace() or ord(char) < 32 for char in url):
            raise ValueError("Invalid survey URL")
        if "\\" in url:
            raise ValueError("Invalid survey URL")
        try:
            parsed = urlsplit(url)
            host = parsed.hostname
            port = parsed.port
        except ValueError:
            raise ValueError("Invalid survey URL") from None
        if (
            parsed.scheme != "https"
            or not host
            or parsed.username is not None
            or parsed.password is not None
            or not parsed.netloc
            or (port is not None and port != 443)
        ):
            raise ValueError("Survey URL must be an external HTTPS address without credentials")
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise ValueError("Survey URL must use a public hostname")
        if host == "localhost" or "." not in host or host.startswith("."):
            raise ValueError("Survey URL must use a public hostname")
        return url


MessageKind = Literal["bill", "survey", "combined", "custom"]
MessageChannel = Literal["sms", "telegram", "bale"]


class MessageText(BaseModel):
    model_config = ConfigDict(extra="forbid")

    greeting: str = Field(default="سلام", max_length=80)
    introduction: str = Field(default="", max_length=200)
    closing: str = Field(default="", max_length=200)

    @field_validator("greeting", "introduction", "closing")
    @classmethod
    def general_text_only(cls, value: str) -> str:
        value = value.strip()
        if (
            re.search(r"[0-9۰-۹٠-٩]|\{[^}]*\}|\S+[./@]\S+", value)
            or "\\" in value
            or any(ord(char) < 32 and char != "\n" for char in value)
        ):
            raise ValueError("Editable text cannot contain numbers, links or placeholders")
        return value


class MessageTemplates(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bill: MessageText = Field(default_factory=lambda: MessageText(
        introduction="صورتحساب این هشتی آماده است.",
        closing="برای پرداخت یا پیگیری وارد حساب هشتی شوید.",
    ))
    survey: MessageText = Field(default_factory=lambda: MessageText(
        introduction="خوشحال می‌شویم نظرت را دربارهٔ این هشتی بدانیم.",
        closing="ممنون که همراه بودی.",
    ))
    combined: MessageText = Field(default_factory=lambda: MessageText(
        introduction="صورتحساب و لینک نظرسنجی این هشتی آماده است.",
        closing="ممنون که همراه بودی.",
    ))

    @model_validator(mode="after")
    def survey_without_financial_claims(self):
        text = " ".join((
            self.survey.greeting, self.survey.introduction, self.survey.closing
        )).replace("ي", "ی").replace("ك", "ک")
        if re.search(r"بدهی|بدهکار|پرداخت|صورتحساب|تسویه|تومان|ریال|مانده|کیف پول", text):
            raise ValueError("Survey-only text cannot request payment")
        return self


class PreviewSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    registration_id: int = Field(gt=0)
    channel: MessageChannel
    kind: MessageKind


class MessagePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[PreviewSelection] = Field(min_length=1, max_length=150)
    templates: MessageTemplates = Field(default_factory=MessageTemplates)
    template_text: str | None = Field(default=None, max_length=800)
    editable_text: str | None = Field(default=None, max_length=800)

    @model_validator(mode="after")
    def unique_registrations(self):
        destinations = [(item.registration_id, item.channel) for item in self.items]
        if len(set(destinations)) != len(destinations):
            raise ValueError("Each registration and channel can appear only once per preview")
        if self.template_text is not None and self.editable_text is not None:
            raise ValueError("Use only one shared message text")
        if self.template_text is not None and len({item.kind for item in self.items}) != 1:
            raise ValueError("One shared template requires one message kind")
        if self.editable_text is not None and len({item.kind for item in self.items}) != 1:
            raise ValueError("One editable message requires one message kind")
        if any(item.kind == "custom" for item in self.items) and self.editable_text is None:
            raise ValueError("Custom messages require editable text")
        return self
