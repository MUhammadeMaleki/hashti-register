"""Add durable event-message drafts, deliveries, attempts, and survey links.

Revision ID: d0a6b91e4f23
Revises: b7d2f4a91c30
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "d0a6b91e4f23"
down_revision = "b7d2f4a91c30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("events", sa.Column("survey_url", sa.Text(), nullable=True))

    op.create_table(
        "event_message_batches",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("event_id", sa.BigInteger(), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default=sa.text("'draft'"), nullable=False),
        sa.Column("draft_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('draft', 'queued')", name=op.f("ck_event_message_batches_status_valid")),
        sa.ForeignKeyConstraint(["event_id"], ["events.id"], name=op.f("fk_event_message_batches_event_id_events"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_event_message_batches_created_by_users"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_event_message_batches")),
    )
    op.create_index(
        "ix_event_message_batches_event_created",
        "event_message_batches",
        ["event_id", "created_at"],
    )

    op.create_table(
        "event_message_deliveries",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("batch_id", sa.BigInteger(), nullable=False),
        sa.Column("registration_id", sa.BigInteger(), nullable=False),
        sa.Column("guest_id", sa.BigInteger(), nullable=False),
        sa.Column("bot_link_id", sa.BigInteger(), nullable=True),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column("destination_snapshot", sa.String(length=255), nullable=False),
        sa.Column("body_text", sa.Text(), nullable=False),
        sa.Column("finance_snapshot_json", postgresql.JSONB(astext_type=sa.Text(), none_as_null=True), nullable=True),
        sa.Column("survey_url_snapshot", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default=sa.text("'queued'"), nullable=False),
        sa.Column("provider_message_id", sa.String(length=128), nullable=True),
        sa.Column("provider_status", sa.String(length=64), nullable=True),
        sa.Column("attempt_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('bill', 'survey', 'combined')", name=op.f("ck_event_message_deliveries_kind_valid")),
        sa.CheckConstraint("channel IN ('sms', 'telegram', 'bale')", name=op.f("ck_event_message_deliveries_channel_valid")),
        sa.CheckConstraint(
            "status IN ('queued', 'processing', 'sent', 'delivered', 'failed', 'unknown', 'stale')",
            name=op.f("ck_event_message_deliveries_status_valid"),
        ),
        sa.CheckConstraint("attempt_count >= 0", name=op.f("ck_event_message_deliveries_attempt_count_nonnegative")),
        sa.CheckConstraint(
            "(kind = 'survey' OR (finance_snapshot_json IS NOT NULL AND "
            "jsonb_typeof(finance_snapshot_json) = 'object')) AND "
            "(kind = 'bill' OR survey_url_snapshot IS NOT NULL)",
            name=op.f("ck_event_message_deliveries_payload_for_kind"),
        ),
        sa.CheckConstraint(
            "(channel = 'sms' AND bot_link_id IS NULL) OR "
            "(channel IN ('telegram', 'bale') AND bot_link_id IS NOT NULL)",
            name=op.f("ck_event_message_deliveries_bot_link_for_channel"),
        ),
        sa.ForeignKeyConstraint(["batch_id"], ["event_message_batches.id"], name=op.f("fk_event_message_deliveries_batch_id_event_message_batches"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["registration_id"], ["registrations.id"], name=op.f("fk_event_message_deliveries_registration_id_registrations"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["guest_id"], ["guests.id"], name=op.f("fk_event_message_deliveries_guest_id_guests"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["bot_link_id"], ["bot_links.id"], name=op.f("fk_event_message_deliveries_bot_link_id_bot_links"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_event_message_deliveries")),
        sa.UniqueConstraint("batch_id", "registration_id", name="uq_event_message_deliveries_batch_registration"),
    )
    op.create_index(
        "ix_event_message_deliveries_registration_created",
        "event_message_deliveries",
        ["registration_id", "created_at"],
    )
    op.create_index(
        "ix_event_message_deliveries_status_created",
        "event_message_deliveries",
        ["status", "created_at"],
    )
    op.create_index(
        "ix_event_message_deliveries_provider_message",
        "event_message_deliveries",
        ["provider_message_id"],
    )

    op.create_table(
        "event_message_attempts",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("delivery_id", sa.BigInteger(), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("provider_message_id", sa.String(length=128), nullable=True),
        sa.Column("error_code", sa.String(length=128), nullable=True),
        sa.CheckConstraint("attempt_number > 0", name=op.f("ck_event_message_attempts_attempt_number_positive")),
        sa.CheckConstraint(
            "outcome IN ('processing', 'sent', 'delivered', 'failed', 'unknown', 'stale')",
            name=op.f("ck_event_message_attempts_outcome_valid"),
        ),
        sa.ForeignKeyConstraint(["delivery_id"], ["event_message_deliveries.id"], name=op.f("fk_event_message_attempts_delivery_id_event_message_deliveries"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_event_message_attempts")),
        sa.UniqueConstraint("delivery_id", "attempt_number", name="uq_event_message_attempts_delivery_number"),
    )
    op.create_index(
        "ix_event_message_attempts_delivery_started",
        "event_message_attempts",
        ["delivery_id", "started_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_event_message_attempts_delivery_started", table_name="event_message_attempts")
    op.drop_table("event_message_attempts")
    op.drop_index("ix_event_message_deliveries_provider_message", table_name="event_message_deliveries")
    op.drop_index("ix_event_message_deliveries_status_created", table_name="event_message_deliveries")
    op.drop_index("ix_event_message_deliveries_registration_created", table_name="event_message_deliveries")
    op.drop_table("event_message_deliveries")
    op.drop_index("ix_event_message_batches_event_created", table_name="event_message_batches")
    op.drop_table("event_message_batches")
    op.drop_column("events", "survey_url")
