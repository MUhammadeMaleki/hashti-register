from dataclasses import dataclass
from typing import Literal

from sqlalchemy.orm import Session

from app.models import BotLink, GuestAccount
from app.repositories import auth as auth_repo


@dataclass(frozen=True)
class GuestActorContext:
    owner_guest_id: int
    actor_type: Literal["guest", "bot_guest"]
    actor_id: int
    channel: Literal["web", "telegram", "bale"]
    guest_account_id: int | None = None
    bot_link_id: int | None = None
    platform_user_id: int | None = None

    def audit_metadata(self) -> dict:
        metadata = {"channel": self.channel}
        if self.actor_type == "bot_guest":
            metadata.update(
                {
                    "bot_link_id": self.bot_link_id,
                    "platform_user_id": self.platform_user_id,
                }
            )
        return metadata


def web_guest_context(account: GuestAccount) -> GuestActorContext:
    return GuestActorContext(
        owner_guest_id=account.guest_id,
        actor_type="guest",
        actor_id=account.id,
        channel="web",
        guest_account_id=account.id,
    )


def bot_guest_context(link: BotLink) -> GuestActorContext:
    if (
        link.actor_type != "guest"
        or link.guest_id is None
        or link.platform not in {"telegram", "bale"}
    ):
        raise ValueError("invalid_guest_bot_link")
    return GuestActorContext(
        owner_guest_id=link.guest_id,
        actor_type="bot_guest",
        actor_id=link.guest_id,
        channel=link.platform,
        bot_link_id=link.id,
        platform_user_id=link.platform_user_id,
    )


def active_bot_guest_context(session: Session, link: BotLink) -> GuestActorContext | None:
    if (
        link.actor_type != "guest"
        or link.guest_id is None
        or link.revoked_at is not None
        or link.platform not in {"telegram", "bale"}
    ):
        return None
    account = auth_repo.guest_account_by_guest_id(session, link.guest_id)
    if account is not None and not account.is_active:
        return None
    return bot_guest_context(link)
