"""Add campaigns, deliveries, attempts, SMS local_id sequence, and registration attribution."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "d9e3f1a4b720"
down_revision = "c8d4e2f1a609"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text("CREATE SEQUENCE campaign_sms_local_id_seq START WITH 1000000000 INCREMENT BY 1"))

    op.create_table(
        "campaigns",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column(
            "target_event_id",
            sa.BigInteger(),
            sa.ForeignKey("events.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "include_poster", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "include_register_buttons",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "status", sa.String(length=16), server_default=sa.text("'draft'"), nullable=False
        ),
        sa.Column("message_template", sa.Text(), nullable=False),
        sa.Column("sms_template", sa.Text(), nullable=True),
        sa.Column(
            "audience_filter_json",
            JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("draft_json", JSONB(), nullable=False),
        sa.Column("telegram_file_id", sa.Text(), nullable=True),
        sa.Column("bale_file_id", sa.Text(), nullable=True),
        sa.Column(
            "source_campaign_id",
            sa.BigInteger(),
            sa.ForeignKey("campaigns.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_by",
            sa.BigInteger(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('event_invite', 'general')", name="ck_campaigns_kind_valid"),
        sa.CheckConstraint(
            "status IN ('draft', 'queued', 'cancelled')", name="ck_campaigns_status_valid"
        ),
        sa.CheckConstraint(
            "(kind = 'event_invite' AND target_event_id IS NOT NULL) OR "
            "(kind = 'general' AND target_event_id IS NULL)",
            name="ck_campaigns_target_event_for_kind",
        ),
        sa.CheckConstraint(
            "kind = 'event_invite' OR include_poster = false",
            name="ck_campaigns_poster_only_for_event_invite",
        ),
    )
    op.create_index("ix_campaigns_created_at", "campaigns", ["created_at"])
    op.create_index("ix_campaigns_target_event", "campaigns", ["target_event_id", "created_at"])

    op.create_table(
        "campaign_deliveries",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "campaign_id",
            sa.BigInteger(),
            sa.ForeignKey("campaigns.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "guest_id",
            sa.BigInteger(),
            sa.ForeignKey("guests.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column(
            "bot_link_id",
            sa.BigInteger(),
            sa.ForeignKey("bot_links.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("destination_snapshot", sa.String(length=255), nullable=False),
        sa.Column("body_text", sa.Text(), nullable=False),
        sa.Column("sms_local_id", sa.BigInteger(), nullable=True, unique=True),
        sa.Column(
            "status", sa.String(length=16), server_default=sa.text("'queued'"), nullable=False
        ),
        sa.Column("failure_kind", sa.String(length=16), nullable=True),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "auto_retry_count", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("provider_message_id", sa.String(length=128), nullable=True),
        sa.Column("provider_status", sa.String(length=64), nullable=True),
        sa.Column("attempt_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("clicked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "campaign_id",
            "guest_id",
            "channel",
            name="uq_campaign_deliveries_campaign_guest_channel",
        ),
        sa.CheckConstraint(
            "channel IN ('telegram', 'bale', 'sms')", name="ck_campaign_deliveries_channel_valid"
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'processing', 'sent', 'delivered', 'failed', 'unknown', 'stale', 'cancelled')",
            name="ck_campaign_deliveries_status_valid",
        ),
        sa.CheckConstraint(
            "failure_kind IS NULL OR failure_kind IN ('retryable', 'permanent')",
            name="ck_campaign_deliveries_failure_kind_valid",
        ),
        sa.CheckConstraint(
            "attempt_count >= 0", name="ck_campaign_deliveries_attempt_count_nonnegative"
        ),
        sa.CheckConstraint(
            "auto_retry_count >= 0", name="ck_campaign_deliveries_auto_retry_count_nonnegative"
        ),
        sa.CheckConstraint(
            "(channel = 'sms' AND bot_link_id IS NULL AND sms_local_id IS NOT NULL) OR "
            "(channel IN ('telegram', 'bale') AND bot_link_id IS NOT NULL AND sms_local_id IS NULL)",
            name="ck_campaign_deliveries_channel_binding_valid",
        ),
    )
    op.create_index(
        "ix_campaign_deliveries_queue",
        "campaign_deliveries",
        ["channel", "status", "next_retry_at", "id"],
        postgresql_where=sa.text("status = 'queued'"),
    )
    op.create_index(
        "ix_campaign_deliveries_campaign_status",
        "campaign_deliveries",
        ["campaign_id", "status", "channel"],
    )
    op.create_index(
        "ix_campaign_deliveries_guest_created",
        "campaign_deliveries",
        ["guest_id", "created_at"],
    )
    op.create_index(
        "ix_campaign_deliveries_provider_msg",
        "campaign_deliveries",
        ["provider_message_id"],
        postgresql_where=sa.text("provider_message_id IS NOT NULL"),
    )

    op.create_table(
        "campaign_attempts",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "delivery_id",
            sa.BigInteger(),
            sa.ForeignKey("campaign_deliveries.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column(
            "trigger", sa.String(length=16), server_default=sa.text("'initial'"), nullable=False
        ),
        sa.Column("sms_local_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("provider_message_id", sa.String(length=128), nullable=True),
        sa.Column("error_code", sa.String(length=128), nullable=True),
        sa.UniqueConstraint(
            "delivery_id", "attempt_number", name="uq_campaign_attempts_delivery_number"
        ),
        sa.CheckConstraint("attempt_number > 0", name="ck_campaign_attempts_attempt_number_positive"),
        sa.CheckConstraint(
            "trigger IN ('initial', 'rate_limit', 'manual_retry')",
            name="ck_campaign_attempts_trigger_valid",
        ),
        sa.CheckConstraint(
            "outcome IN ('processing', 'sent', 'delivered', 'failed', 'unknown', 'stale')",
            name="ck_campaign_attempts_outcome_valid",
        ),
    )
    op.create_index(
        "ix_campaign_attempts_delivery_started",
        "campaign_attempts",
        ["delivery_id", "started_at"],
    )

    op.add_column(
        "registrations",
        sa.Column(
            "source_campaign_id",
            sa.BigInteger(),
            sa.ForeignKey("campaigns.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "registrations",
        sa.Column("source_campaign_channel", sa.String(length=16), nullable=True),
    )
    op.create_check_constraint(
        "ck_registrations_source_campaign_valid",
        "registrations",
        "(source_campaign_id IS NULL AND source_campaign_channel IS NULL) OR "
        "(source_campaign_id IS NOT NULL AND source_campaign_channel IS NOT NULL "
        "AND source_campaign_channel IN ('telegram', 'bale', 'sms'))",
    )
    op.create_index(
        "ix_registrations_source_campaign",
        "registrations",
        ["source_campaign_id"],
        postgresql_where=sa.text("source_campaign_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_registrations_source_campaign", table_name="registrations")
    op.drop_constraint("ck_registrations_source_campaign_valid", "registrations", type_="check")
    op.drop_column("registrations", "source_campaign_channel")
    op.drop_column("registrations", "source_campaign_id")

    op.drop_index("ix_campaign_attempts_delivery_started", table_name="campaign_attempts")
    op.drop_table("campaign_attempts")

    op.drop_index("ix_campaign_deliveries_provider_msg", table_name="campaign_deliveries")
    op.drop_index("ix_campaign_deliveries_guest_created", table_name="campaign_deliveries")
    op.drop_index("ix_campaign_deliveries_campaign_status", table_name="campaign_deliveries")
    op.drop_index("ix_campaign_deliveries_queue", table_name="campaign_deliveries")
    op.drop_table("campaign_deliveries")

    op.drop_index("ix_campaigns_target_event", table_name="campaigns")
    op.drop_index("ix_campaigns_created_at", table_name="campaigns")
    op.drop_table("campaigns")

    op.execute(sa.text("DROP SEQUENCE IF EXISTS campaign_sms_local_id_seq"))
