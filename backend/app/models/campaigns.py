"""Durable campaign drafts, deliveries, and delivery attempts."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Sequence,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

CAMPAIGN_SMS_LOCAL_ID_SEQ = Sequence("campaign_sms_local_id_seq", start=1_000_000_000, increment=1)


class Campaign(Base):
    __tablename__ = "campaigns"
    __table_args__ = (
        CheckConstraint("kind IN ('event_invite', 'general')", name="kind_valid"),
        CheckConstraint("status IN ('draft', 'queued', 'cancelled')", name="status_valid"),
        CheckConstraint(
            "(kind = 'event_invite' AND target_event_id IS NOT NULL) OR "
            "(kind = 'general' AND target_event_id IS NULL)",
            name="target_event_for_kind",
        ),
        CheckConstraint(
            "kind = 'event_invite' OR include_poster = false",
            name="poster_only_for_event_invite",
        ),
        Index("ix_campaigns_created_at", "created_at"),
        Index("ix_campaigns_target_event", "target_event_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    target_event_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("events.id", ondelete="RESTRICT")
    )
    include_poster: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), nullable=False
    )
    include_register_buttons: Mapped[bool] = mapped_column(
        Boolean, server_default=text("true"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(16), server_default=text("'draft'"), nullable=False
    )
    message_template: Mapped[str] = mapped_column(Text, nullable=False)
    sms_template: Mapped[str | None] = mapped_column(Text)
    audience_filter_json: Mapped[dict] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb"), nullable=False
    )
    draft_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    telegram_file_id: Mapped[str | None] = mapped_column(Text)
    bale_file_id: Mapped[str | None] = mapped_column(Text)
    source_campaign_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("campaigns.id", ondelete="SET NULL")
    )
    created_by: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CampaignDelivery(Base):
    __tablename__ = "campaign_deliveries"
    __table_args__ = (
        UniqueConstraint(
            "campaign_id",
            "guest_id",
            "channel",
            name="uq_campaign_deliveries_campaign_guest_channel",
        ),
        CheckConstraint("channel IN ('telegram', 'bale', 'sms')", name="channel_valid"),
        CheckConstraint(
            "status IN ('queued', 'processing', 'sent', 'delivered', "
            "'failed', 'unknown', 'stale', 'cancelled')",
            name="status_valid",
        ),
        CheckConstraint(
            "failure_kind IS NULL OR failure_kind IN ('retryable', 'permanent')",
            name="failure_kind_valid",
        ),
        CheckConstraint("attempt_count >= 0", name="attempt_count_nonnegative"),
        CheckConstraint("auto_retry_count >= 0", name="auto_retry_count_nonnegative"),
        CheckConstraint(
            "(channel = 'sms' AND bot_link_id IS NULL AND sms_local_id IS NOT NULL) OR "
            "(channel IN ('telegram', 'bale') AND bot_link_id IS NOT NULL "
            "AND sms_local_id IS NULL)",
            name="channel_binding_valid",
        ),
        Index(
            "ix_campaign_deliveries_queue",
            "channel",
            "status",
            "next_retry_at",
            "id",
            postgresql_where=text("status = 'queued'"),
        ),
        Index("ix_campaign_deliveries_campaign_status", "campaign_id", "status", "channel"),
        Index("ix_campaign_deliveries_guest_created", "guest_id", "created_at"),
        Index(
            "ix_campaign_deliveries_provider_msg",
            "provider_message_id",
            postgresql_where=text("provider_message_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    campaign_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("campaigns.id", ondelete="RESTRICT"), nullable=False
    )
    guest_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("guests.id", ondelete="RESTRICT"), nullable=False
    )
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    bot_link_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("bot_links.id", ondelete="RESTRICT")
    )
    destination_snapshot: Mapped[str] = mapped_column(String(255), nullable=False)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    sms_local_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    status: Mapped[str] = mapped_column(
        String(16), server_default=text("'queued'"), nullable=False
    )
    failure_kind: Mapped[str | None] = mapped_column(String(16))
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    auto_retry_count: Mapped[int] = mapped_column(
        Integer, server_default=text("0"), nullable=False
    )
    provider_message_id: Mapped[str | None] = mapped_column(String(128))
    provider_status: Mapped[str | None] = mapped_column(String(64))
    attempt_count: Mapped[int] = mapped_column(Integer, server_default=text("0"), nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
    clicked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CampaignAttempt(Base):
    __tablename__ = "campaign_attempts"
    __table_args__ = (
        UniqueConstraint(
            "delivery_id",
            "attempt_number",
            name="uq_campaign_attempts_delivery_number",
        ),
        CheckConstraint("attempt_number > 0", name="attempt_number_positive"),
        CheckConstraint(
            "trigger IN ('initial', 'rate_limit', 'manual_retry')",
            name="trigger_valid",
        ),
        CheckConstraint(
            "outcome IN ('processing', 'sent', 'delivered', 'failed', 'unknown', 'stale')",
            name="outcome_valid",
        ),
        Index("ix_campaign_attempts_delivery_started", "delivery_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    delivery_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("campaign_deliveries.id", ondelete="RESTRICT"), nullable=False
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    trigger: Mapped[str] = mapped_column(
        String(16), server_default=text("'initial'"), nullable=False
    )
    sms_local_id: Mapped[int | None] = mapped_column(BigInteger)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(128))
    error_code: Mapped[str | None] = mapped_column(String(128))
