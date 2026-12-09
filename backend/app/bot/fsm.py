"""PostgreSQL-backed conversation FSM with per-chat row locks, expiry, and flow_nonce."""

import secrets
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.bot import Platform
from app.models import BotConversation
from app.repositories import bot as bot_repo

CONVERSATION_TTL = timedelta(minutes=30)


class BotState(StrEnum):
    IDLE = "IDLE"

    LINK_AWAIT_CONTACT = "LINK_AWAIT_CONTACT"
    LINK_CONFIRM_NEW_GUEST = "LINK_CONFIRM_NEW_GUEST"
    LINK_NEW_GUEST_FIRST_NAME = "LINK_NEW_GUEST_FIRST_NAME"
    LINK_NEW_GUEST_LAST_NAME = "LINK_NEW_GUEST_LAST_NAME"
    LINK_AWAIT_CODE = "LINK_AWAIT_CODE"

    REG_FIRST_NAME = "REG_FIRST_NAME"
    REG_LAST_NAME = "REG_LAST_NAME"
    REG_PHONE = "REG_PHONE"
    REG_REVIEW_GROUP = "REG_REVIEW_GROUP"
    REG_EDIT_SELECT = "REG_EDIT_SELECT"

    PAY_SELECT_EVENT = "PAY_SELECT_EVENT"
    PAY_AMOUNT = "PAY_AMOUNT"
    PAY_EVIDENCE = "PAY_EVIDENCE"
    PAY_CONFIRM = "PAY_CONFIRM"

    REVIEW_REJECT_REASON = "REVIEW_REJECT_REASON"

    SETTLE_CONFIRM = "SETTLE_CONFIRM"


def generate_flow_nonce() -> str:
    """Return an 8-character random hex nonce for callback button validation."""
    return secrets.token_hex(4)


class ConversationHandle:
    """Mutable handle over a row-locked BotConversation inside a single DB transaction."""

    def __init__(
        self,
        conversation: BotConversation,
        *,
        now: datetime,
        was_expired: bool,
    ):
        self._conversation = conversation
        self._now = now
        self.was_expired = was_expired

    @property
    def state(self) -> str:
        return self._conversation.state

    @property
    def flow_nonce(self) -> str | None:
        return self._conversation.flow_nonce

    @property
    def payload(self) -> dict[str, Any]:
        return dict(self._conversation.payload_json or {})

    @property
    def link_code_failed_attempts(self) -> int:
        return self._conversation.link_code_failed_attempts

    @property
    def link_code_window_started_at(self) -> datetime | None:
        return self._conversation.link_code_window_started_at

    @property
    def expires_at(self) -> datetime:
        return self._conversation.expires_at

    def touch(self) -> None:
        self._conversation.expires_at = self._now + CONVERSATION_TTL

    def verify_nonce(self, candidate: str | None) -> bool:
        expected = self._conversation.flow_nonce
        if not expected or not candidate:
            return False
        return secrets.compare_digest(expected, candidate)

    def set_state(
        self,
        state: BotState | str,
        payload: dict[str, Any] | None = None,
        *,
        generate_nonce: bool = False,
        keep_nonce: bool = False,
    ) -> str | None:
        self._conversation.state = str(state)
        if payload is not None:
            if str(state).startswith("LINK_") and self.payload.get("payment_return"):
                payload = {**payload, "payment_return": self.payload["payment_return"]}
            self._conversation.payload_json = dict(payload)
        if generate_nonce:
            self._conversation.flow_nonce = generate_flow_nonce()
        elif not keep_nonce:
            self._conversation.flow_nonce = None
        self.touch()
        return self._conversation.flow_nonce

    def update_payload(self, **updates: Any) -> dict[str, Any]:
        merged = self.payload
        merged.update(updates)
        self._conversation.payload_json = merged
        self.touch()
        return merged

    def reset_to_idle(self, *, preserve_payment_return: bool = False) -> None:
        """Reset only flow state/nonce/payload; NEVER touch link_code rate-limit columns."""
        payment_return = self.payload.get("payment_return") if preserve_payment_return else None
        bot_repo.reset_conversation_flow(
            self._conversation, expires_at=self._now + CONVERSATION_TTL
        )
        if payment_return:
            self.update_payload(payment_return=payment_return)


@contextmanager
def locked_conversation(
    session_factory: sessionmaker[Session],
    *,
    platform: Platform,
    chat_id: int,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Iterator[tuple[Session, ConversationHandle]]:
    """Acquire a FOR UPDATE lock on (platform, chat_id), auto-resetting expired flows."""
    now = now_fn()
    with session_factory() as session, session.begin():
        conversation = bot_repo.ensure_conversation_for_update(
            session,
            platform,
            chat_id,
            default_expires_at=now + CONVERSATION_TTL,
        )
        was_expired = False
        if conversation.expires_at <= now and (
            conversation.state != BotState.IDLE
            or (conversation.payload_json or {}).get("payment_return")
        ):
            bot_repo.reset_conversation_flow(conversation, expires_at=now + CONVERSATION_TTL)
            was_expired = True
        handle = ConversationHandle(conversation, now=now, was_expired=was_expired)
        yield session, handle
