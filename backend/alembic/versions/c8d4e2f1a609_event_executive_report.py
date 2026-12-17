"""Private executive report for each event."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "c8d4e2f1a609"
down_revision = "a6d3e1f8b204"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("event_content", sa.Column("executive_report", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("event_content", "executive_report")
