"""Durable event-message previews, deliveries, and delivery attempts."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class EventMessageBatch(Base):
    __tablename__ = "event_message_batches"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'queued')", name="status_valid"),
        Index("ix_event_message_batches_event_created", "event_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    event_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("events.id", ondelete="RESTRICT"), nullable=False
    )
    created_by: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(16), server_default=text("'draft'"), nullable=False
    )
    draft_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EventMessageDelivery(Base):
    __tablename__ = "event_message_deliveries"
    __table_args__ = (
        UniqueConstraint(
            "batch_id", "registration_id", "channel",
            name="uq_event_message_deliveries_batch_registration_channel"
        ),
        CheckConstraint("kind IN ('bill', 'survey', 'combined', 'custom')", name="kind_valid"),
        CheckConstraint("channel IN ('sms', 'telegram', 'bale')", name="channel_valid"),
        CheckConstraint(
            "status IN ('queued', 'processing', 'sent', 'delivered', 'failed', 'unknown', 'stale')",
            name="status_valid",
        ),
        CheckConstraint("attempt_count >= 0", name="attempt_count_nonnegative"),
        CheckConstraint(
            "(kind IN ('survey', 'custom') OR (finance_snapshot_json IS NOT NULL AND "
            "jsonb_typeof(finance_snapshot_json) = 'object')) AND "
            "(kind IN ('bill', 'custom') OR survey_url_snapshot IS NOT NULL)",
            name="payload_for_kind",
        ),
        CheckConstraint(
            "(channel = 'sms' AND bot_link_id IS NULL) OR "
            "(channel IN ('telegram', 'bale') AND bot_link_id IS NOT NULL)",
            name="bot_link_for_channel",
        ),
        Index("ix_event_message_deliveries_registration_created", "registration_id", "created_at"),
        Index("ix_event_message_deliveries_status_created", "status", "created_at"),
        Index("ix_event_message_deliveries_provider_message", "provider_message_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    batch_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("event_message_batches.id", ondelete="RESTRICT"), nullable=False
    )
    registration_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("registrations.id", ondelete="RESTRICT"), nullable=False
    )
    guest_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("guests.id", ondelete="RESTRICT"), nullable=False
    )
    bot_link_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("bot_links.id", ondelete="RESTRICT")
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    destination_snapshot: Mapped[str] = mapped_column(String(255), nullable=False)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    finance_snapshot_json: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    survey_url_snapshot: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(16), server_default=text("'queued'"), nullable=False
    )
    provider_message_id: Mapped[str | None] = mapped_column(String(128))
    provider_status: Mapped[str | None] = mapped_column(String(64))
    attempt_count: Mapped[int] = mapped_column(Integer, server_default=text("0"), nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EventMessageAttempt(Base):
    __tablename__ = "event_message_attempts"
    __table_args__ = (
        UniqueConstraint(
            "delivery_id", "attempt_number", name="uq_event_message_attempts_delivery_number"
        ),
        CheckConstraint("attempt_number > 0", name="attempt_number_positive"),
        CheckConstraint(
            "outcome IN ('processing', 'sent', 'delivered', 'failed', 'unknown', 'stale')",
            name="outcome_valid",
        ),
        Index("ix_event_message_attempts_delivery_started", "delivery_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    delivery_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("event_message_deliveries.id", ondelete="RESTRICT"), nullable=False
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(128))
    error_code: Mapped[str | None] = mapped_column(String(128))
