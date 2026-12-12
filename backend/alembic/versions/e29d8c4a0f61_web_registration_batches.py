"""Record authenticated web registration attempts and membership attribution.

Revision ID: e29d8c4a0f61
Revises: d7b15f0c283e
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "e29d8c4a0f61"
down_revision = "d7b15f0c283e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "web_registration_batches",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "event_id",
            sa.BigInteger(),
            sa.ForeignKey("events.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "account_id",
            sa.BigInteger(),
            sa.ForeignKey("guest_accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "guest_id",
            sa.BigInteger(),
            sa.ForeignKey("guests.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("result_json", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("event_id", "account_id", "request_id"),
    )
    op.create_table(
        "web_registration_members",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "batch_id",
            sa.BigInteger(),
            sa.ForeignKey("web_registration_batches.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("member_index", sa.Integer(), nullable=False),
        sa.Column(
            "registration_id",
            sa.BigInteger(),
            sa.ForeignKey("registrations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "guest_id",
            sa.BigInteger(),
            sa.ForeignKey("guests.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(20), nullable=False),
        sa.UniqueConstraint("batch_id", "member_index"),
    )


def downgrade() -> None:
    op.drop_table("web_registration_members")
    op.drop_table("web_registration_batches")
