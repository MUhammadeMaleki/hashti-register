"""Remember gallery image digests to make upload retries idempotent."""

import sqlalchemy as sa

from alembic import op

revision = "a6d3e1f8b204"
down_revision = "f2c1a8b7d903"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("event_gallery_images", sa.Column("image_sha256", sa.String(64)))
    op.create_unique_constraint(
        "uq_event_gallery_image_digest", "event_gallery_images", ["event_id", "image_sha256"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_event_gallery_image_digest", "event_gallery_images", type_="unique")
    op.drop_column("event_gallery_images", "image_sha256")
