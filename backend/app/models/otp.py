"""Short-lived OTP challenges and durable send-rate buckets."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AuthOtpChallenge(Base):
    __tablename__ = "auth_otp_challenges"
    __table_args__ = (
        CheckConstraint(
            "purpose IN ('access', 'password_reset', 'set_password')", name="purpose_valid"
        ),
        CheckConstraint(
            "status IN ('pending', 'sent', 'uncertain', 'failed')", name="status_valid"
        ),
        CheckConstraint("attempts >= 0 AND attempts <= 5", name="attempts_valid"),
        CheckConstraint("expires_at > created_at", name="expiry_valid"),
        Index("ix_auth_otp_challenges_phone_purpose_created", "phone_key", "purpose", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    phone_key: Mapped[str] = mapped_column(String(64), nullable=False)
    browser_key: Mapped[str] = mapped_column(String(64), nullable=False)
    purpose: Mapped[str] = mapped_column(String(24), nullable=False)
    code_mac: Mapped[str] = mapped_column(String(64), nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, server_default=text("1"), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"), nullable=False)
    status: Mapped[str] = mapped_column(
        String(12), server_default=text("'pending'"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthOtpRateBucket(Base):
    __tablename__ = "auth_otp_rate_buckets"
    __table_args__ = (
        UniqueConstraint("scope", "subject_key", "window_started_at"),
        CheckConstraint("scope IN ('phone_hour', 'phone_day', 'origin_hour')", name="scope_valid"),
        CheckConstraint("count > 0", name="count_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    scope: Mapped[str] = mapped_column(String(20), nullable=False)
    subject_key: Mapped[str] = mapped_column(String(64), nullable=False)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    count: Mapped[int] = mapped_column(Integer, nullable=False)


class AuthOtpGrant(Base):
    __tablename__ = "auth_otp_grants"
    __table_args__ = (
        UniqueConstraint("token_hash"),
        CheckConstraint(
            "purpose IN ('access', 'password_reset', 'set_password')", name="purpose_valid"
        ),
        Index("ix_auth_otp_grants_expires", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    phone: Mapped[str] = mapped_column(String(11), nullable=False)
    browser_key: Mapped[str] = mapped_column(String(64), nullable=False)
    purpose: Mapped[str] = mapped_column(String(24), nullable=False)
    account_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("guest_accounts.id", ondelete="RESTRICT")
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
