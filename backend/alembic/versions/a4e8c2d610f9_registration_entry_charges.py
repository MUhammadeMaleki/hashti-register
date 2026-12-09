"""Allow system-created entry charges at registration; preserve historical accounts.

Revision ID: a4e8c2d610f9
Revises: f83d4b7e91a2
"""

from alembic import op

revision = "a4e8c2d610f9"
down_revision = "f83d4b7e91a2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("event_charges", "created_by", nullable=True)


def downgrade() -> None:
    # Refuse to invent a staff author or erase charges when reverting this schema.
    op.alter_column("event_charges", "created_by", nullable=False)
