from pydantic import model_validator

from app.bot import Platform
from app.bot.clients.bale import BALE_CAPABILITIES
from app.schemas.base import StrictBody


class BotLinkTokenRequest(StrictBody):
    platform: Platform
    short_code: bool | None = None

    @model_validator(mode="after")
    def resolve_short_code(self) -> "BotLinkTokenRequest":
        if self.short_code is None:
            self.short_code = (
                not BALE_CAPABILITIES.supports_deep_link if self.platform == "bale" else False
            )
        if self.short_code and self.platform != "bale":
            raise ValueError("short_code is only supported for bale")
        return self
