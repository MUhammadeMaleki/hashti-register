"""Optional post-event public content."""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Identity,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class EventContent(Base):
    __tablename__ = "event_content"
    __table_args__ = (
        CheckConstraint(
            "video_duration_seconds IS NULL OR video_duration_seconds >= 0",
            name="video_duration_nonnegative",
        ),
    )

    event_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("events.id", ondelete="CASCADE"), primary_key=True
    )
    report_title: Mapped[str | None] = mapped_column(String(255))
    report_document: Mapped[dict | None] = mapped_column(JSONB)
    audio_url: Mapped[str | None] = mapped_column(Text)
    video_title: Mapped[str | None] = mapped_column(String(255))
    video_summary: Mapped[str | None] = mapped_column(Text)
    video_image_path: Mapped[str | None] = mapped_column(Text)
    video_duration_seconds: Mapped[int | None] = mapped_column(Integer)
    video_url: Mapped[str | None] = mapped_column(Text)
    executive_report: Mapped[dict | None] = mapped_column(JSONB)


class EventGalleryImage(Base):
    __tablename__ = "event_gallery_images"
    __table_args__ = (
        UniqueConstraint("event_id", "display_order", name="uq_event_gallery_order"),
        UniqueConstraint("event_id", "image_sha256", name="uq_event_gallery_image_digest"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    event_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True
    )
    image_path: Mapped[str] = mapped_column(Text, nullable=False)
    image_sha256: Mapped[str | None] = mapped_column(String(64))
    display_order: Mapped[int] = mapped_column(Integer, nullable=False)


class EventRelatedContent(Base):
    __tablename__ = "event_related_content"
    __table_args__ = (UniqueConstraint("event_id", "display_order", name="uq_event_related_order"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    event_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    image_path: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False)
