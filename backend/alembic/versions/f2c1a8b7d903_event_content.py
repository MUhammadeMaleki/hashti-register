"""Optional post-event report, video, gallery and related content."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "f2c1a8b7d903"
down_revision = "e29d8c4a0f61"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "event_content",
        sa.Column(
            "event_id",
            sa.BigInteger(),
            sa.ForeignKey("events.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("report_title", sa.String(255)),
        sa.Column("report_document", JSONB()),
        sa.Column("audio_url", sa.Text()),
        sa.Column("video_title", sa.String(255)),
        sa.Column("video_summary", sa.Text()),
        sa.Column("video_image_path", sa.Text()),
        sa.Column("video_duration_seconds", sa.Integer()),
        sa.Column("video_url", sa.Text()),
        sa.CheckConstraint(
            "video_duration_seconds IS NULL OR video_duration_seconds >= 0",
            name="video_duration_nonnegative",
        ),
    )
    op.create_table(
        "event_gallery_images",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "event_id",
            sa.BigInteger(),
            sa.ForeignKey("events.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("image_path", sa.Text(), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.UniqueConstraint("event_id", "display_order", name="uq_event_gallery_order"),
    )
    op.create_index("ix_event_gallery_event", "event_gallery_images", ["event_id"])
    op.create_table(
        "event_related_content",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "event_id",
            sa.BigInteger(),
            sa.ForeignKey("events.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("summary", sa.Text()),
        sa.Column("image_path", sa.Text()),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.UniqueConstraint("event_id", "display_order", name="uq_event_related_order"),
    )
    op.create_index("ix_event_related_event", "event_related_content", ["event_id"])


def downgrade() -> None:
    op.drop_index("ix_event_related_event", table_name="event_related_content")
    op.drop_table("event_related_content")
    op.drop_index("ix_event_gallery_event", table_name="event_gallery_images")
    op.drop_table("event_gallery_images")
    op.drop_table("event_content")
