from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class BotLink(Base):
    __tablename__ = "bot_links"
    __table_args__ = (
        CheckConstraint("platform IN ('telegram', 'bale')", name="platform_valid"),
        CheckConstraint(
            "(actor_type = 'guest' AND guest_id IS NOT NULL AND user_id IS NULL) OR "
            "(actor_type = 'user' AND user_id IS NOT NULL AND guest_id IS NULL)",
            name="actor_target_valid",
        ),
        CheckConstraint(
            "linked_via IN ('share_contact', 'web_token', 'admin_token')",
            name="linked_via_valid",
        ),
        Index(
            "uq_bot_links_active_platform_user_actor",
            "platform",
            "platform_user_id",
            "actor_type",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
        Index(
            "uq_bot_links_active_guest",
            "platform",
            "guest_id",
            unique=True,
            postgresql_where=text("guest_id IS NOT NULL AND revoked_at IS NULL"),
        ),
        Index(
            "uq_bot_links_active_user",
            "platform",
            "user_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL AND revoked_at IS NULL"),
        ),
        Index("ix_bot_links_guest", "guest_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    platform: Mapped[str] = mapped_column(String(16), nullable=False)
    platform_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    platform_chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    guest_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("guests.id", ondelete="RESTRICT")
    )
    user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    linked_via: Mapped[str] = mapped_column(String(24), nullable=False)
    linked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_reason: Mapped[str | None] = mapped_column(String(64))


class BotLinkToken(Base):
    __tablename__ = "bot_link_tokens"
    __table_args__ = (
        UniqueConstraint("token_hash"),
        CheckConstraint("platform IN ('telegram', 'bale')", name="platform_valid"),
        CheckConstraint(
            "(actor_type = 'guest' AND guest_id IS NOT NULL AND user_id IS NULL) OR "
            "(actor_type = 'user' AND user_id IS NOT NULL AND guest_id IS NULL)",
            name="actor_target_valid",
        ),
        Index("ix_bot_link_tokens_guest", "guest_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    platform: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    guest_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("guests.id", ondelete="RESTRICT")
    )
    user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    issued_by_type: Mapped[str] = mapped_column(String(16), nullable=False)
    issued_by_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BotConversation(Base):
    __tablename__ = "bot_conversations"
    __table_args__ = (
        UniqueConstraint("platform", "chat_id"),
        CheckConstraint("platform IN ('telegram', 'bale')", name="platform_valid"),
        CheckConstraint(
            "link_code_failed_attempts >= 0", name="link_code_attempts_nonnegative"
        ),
        Index("ix_bot_conversations_expires_at", "expires_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    platform: Mapped[str] = mapped_column(String(16), nullable=False)
    chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    state: Mapped[str] = mapped_column(String(64), server_default="IDLE", nullable=False)
    flow_nonce: Mapped[str | None] = mapped_column(String(16))
    payload_json: Mapped[dict] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb"), nullable=False
    )
    link_code_failed_attempts: Mapped[int] = mapped_column(
        Integer, server_default=text("0"), nullable=False
    )
    link_code_window_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class BotProcessedUpdate(Base):
    __tablename__ = "bot_processed_updates"
    __table_args__ = (
        PrimaryKeyConstraint("platform", "update_id"),
        CheckConstraint("platform IN ('telegram', 'bale')", name="platform_valid"),
        CheckConstraint(
            "status IN ('processing', 'processed', 'failed_permanent')", name="status_valid"
        ),
        Index(
            "ix_bot_processed_updates_platform_status_update",
            "platform",
            "status",
            "update_id",
        ),
        Index("ix_bot_processed_updates_status_updated", "status", "updated_at"),
    )

    platform: Mapped[str] = mapped_column(String(16), nullable=False)
    update_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    last_error: Mapped[str | None] = mapped_column(Text)


class BotOutbox(Base):
    __tablename__ = "bot_outbox"
    __table_args__ = (
        UniqueConstraint("dedup_key"),
        CheckConstraint("platform IN ('telegram', 'bale')", name="platform_valid"),
        CheckConstraint(
            "event_type IN ('registration_created', 'payment_submitted', "
            "'payment_reviewed', 'payment_buttons_clear')",
            name="event_type_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'processing', 'sent', 'skipped', 'dead')",
            name="status_valid",
        ),
        CheckConstraint("attempt_count >= 0", name="attempt_count_nonnegative"),
        Index(
            "ix_bot_outbox_ready",
            "status",
            "next_retry_at",
            postgresql_where=text("status IN ('pending', 'processing')"),
        ),
        Index("ix_bot_outbox_event_ref", "event_type", "ref_entity_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    dedup_key: Mapped[str] = mapped_column(String(128), nullable=False)
    platform: Mapped[str] = mapped_column(String(16), nullable=False)
    bot_link_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("bot_links.id", ondelete="RESTRICT"), nullable=False
    )
    chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    ref_entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    ref_entity_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    parent_outbox_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("bot_outbox.id", ondelete="RESTRICT")
    )
    payload_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), server_default="pending", nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, server_default=text("0"), nullable=False)
    next_retry_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_error: Mapped[str | None] = mapped_column(Text)
    sent_message_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
