"""Add bot registration links, conversations, deduplication, and outbox.

Revision ID: b7d2f4a91c30
Revises: a7b61c4d92e0
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "b7d2f4a91c30"
down_revision = "a7b61c4d92e0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_registrations_source_valid"), "registrations", type_="check")
    op.create_check_constraint(
        op.f("ck_registrations_source_valid"),
        "registrations",
        "source IN ('public', 'admin', 'telegram', 'bale')",
    )
    op.add_column(
        "payment_submissions",
        sa.Column("source", sa.String(length=16), server_default="web", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_payment_submissions_source_valid"),
        "payment_submissions",
        "source IN ('web', 'telegram', 'bale')",
    )
    for table_name in ("wallet_transactions", "audit_logs"):
        op.drop_constraint(op.f(f"ck_{table_name}_actor_type_valid"), table_name, type_="check")
        op.create_check_constraint(
            op.f(f"ck_{table_name}_actor_type_valid"),
            table_name,
            "actor_type IN ('user', 'guest', 'system', 'bot_guest')",
        )

    op.create_table(
        "bot_links",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("platform", sa.String(length=16), nullable=False),
        sa.Column("platform_user_id", sa.BigInteger(), nullable=False),
        sa.Column("platform_chat_id", sa.BigInteger(), nullable=False),
        sa.Column("actor_type", sa.String(length=16), nullable=False),
        sa.Column("guest_id", sa.BigInteger(), nullable=True),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column("linked_via", sa.String(length=24), nullable=False),
        sa.Column("linked_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_reason", sa.String(length=64), nullable=True),
        sa.CheckConstraint("platform IN ('telegram', 'bale')", name=op.f("ck_bot_links_platform_valid")),
        sa.CheckConstraint(
            "(actor_type = 'guest' AND guest_id IS NOT NULL AND user_id IS NULL) OR "
            "(actor_type = 'user' AND user_id IS NOT NULL AND guest_id IS NULL)",
            name=op.f("ck_bot_links_actor_target_valid"),
        ),
        sa.CheckConstraint(
            "linked_via IN ('share_contact', 'web_token', 'admin_token')",
            name=op.f("ck_bot_links_linked_via_valid"),
        ),
        sa.ForeignKeyConstraint(["guest_id"], ["guests.id"], name=op.f("fk_bot_links_guest_id_guests"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_bot_links_user_id_users"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bot_links")),
    )
    op.create_index(
        "uq_bot_links_active_platform_user_actor",
        "bot_links",
        ["platform", "platform_user_id", "actor_type"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_index(
        "uq_bot_links_active_guest",
        "bot_links",
        ["platform", "guest_id"],
        unique=True,
        postgresql_where=sa.text("guest_id IS NOT NULL AND revoked_at IS NULL"),
    )
    op.create_index(
        "uq_bot_links_active_user",
        "bot_links",
        ["platform", "user_id"],
        unique=True,
        postgresql_where=sa.text("user_id IS NOT NULL AND revoked_at IS NULL"),
    )
    op.create_index("ix_bot_links_guest", "bot_links", ["guest_id"], unique=False)

    op.create_table(
        "bot_link_tokens",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("platform", sa.String(length=16), nullable=False),
        sa.Column("actor_type", sa.String(length=16), nullable=False),
        sa.Column("guest_id", sa.BigInteger(), nullable=True),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column("issued_by_type", sa.String(length=16), nullable=False),
        sa.Column("issued_by_id", sa.BigInteger(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("platform IN ('telegram', 'bale')", name=op.f("ck_bot_link_tokens_platform_valid")),
        sa.CheckConstraint(
            "(actor_type = 'guest' AND guest_id IS NOT NULL AND user_id IS NULL) OR "
            "(actor_type = 'user' AND user_id IS NOT NULL AND guest_id IS NULL)",
            name=op.f("ck_bot_link_tokens_actor_target_valid"),
        ),
        sa.ForeignKeyConstraint(["guest_id"], ["guests.id"], name=op.f("fk_bot_link_tokens_guest_id_guests"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_bot_link_tokens_user_id_users"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bot_link_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_bot_link_tokens_token_hash")),
    )
    op.create_index("ix_bot_link_tokens_guest", "bot_link_tokens", ["guest_id"], unique=False)

    op.create_table(
        "bot_conversations",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("platform", sa.String(length=16), nullable=False),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.String(length=64), server_default="IDLE", nullable=False),
        sa.Column("flow_nonce", sa.String(length=16), nullable=True),
        sa.Column("payload_json", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("link_code_failed_attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("link_code_window_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("platform IN ('telegram', 'bale')", name=op.f("ck_bot_conversations_platform_valid")),
        sa.CheckConstraint("link_code_failed_attempts >= 0", name=op.f("ck_bot_conversations_link_code_attempts_nonnegative")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bot_conversations")),
        sa.UniqueConstraint("platform", "chat_id", name=op.f("uq_bot_conversations_platform")),
    )
    op.create_index("ix_bot_conversations_expires_at", "bot_conversations", ["expires_at"], unique=False)

    op.create_table(
        "bot_processed_updates",
        sa.Column("platform", sa.String(length=16), nullable=False),
        sa.Column("update_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.CheckConstraint("platform IN ('telegram', 'bale')", name=op.f("ck_bot_processed_updates_platform_valid")),
        sa.CheckConstraint(
            "status IN ('processing', 'processed', 'failed_permanent')",
            name=op.f("ck_bot_processed_updates_status_valid"),
        ),
        sa.PrimaryKeyConstraint("platform", "update_id", name=op.f("pk_bot_processed_updates")),
    )
    op.create_index(
        "ix_bot_processed_updates_platform_status_update",
        "bot_processed_updates",
        ["platform", "status", "update_id"],
        unique=False,
    )
    op.create_index(
        "ix_bot_processed_updates_status_updated",
        "bot_processed_updates",
        ["status", "updated_at"],
        unique=False,
    )

    op.create_table(
        "bot_outbox",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("dedup_key", sa.String(length=128), nullable=False),
        sa.Column("platform", sa.String(length=16), nullable=False),
        sa.Column("bot_link_id", sa.BigInteger(), nullable=False),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("ref_entity_type", sa.String(length=32), nullable=False),
        sa.Column("ref_entity_id", sa.BigInteger(), nullable=False),
        sa.Column("parent_outbox_id", sa.BigInteger(), nullable=True),
        sa.Column("payload_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("sent_message_id", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("platform IN ('telegram', 'bale')", name=op.f("ck_bot_outbox_platform_valid")),
        sa.CheckConstraint(
            "event_type IN ('registration_created', 'payment_submitted', 'payment_reviewed', 'payment_buttons_clear')",
            name=op.f("ck_bot_outbox_event_type_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'sent', 'skipped', 'dead')",
            name=op.f("ck_bot_outbox_status_valid"),
        ),
        sa.CheckConstraint("attempt_count >= 0", name=op.f("ck_bot_outbox_attempt_count_nonnegative")),
        sa.ForeignKeyConstraint(["bot_link_id"], ["bot_links.id"], name=op.f("fk_bot_outbox_bot_link_id_bot_links"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["parent_outbox_id"], ["bot_outbox.id"], name=op.f("fk_bot_outbox_parent_outbox_id_bot_outbox"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bot_outbox")),
        sa.UniqueConstraint("dedup_key", name=op.f("uq_bot_outbox_dedup_key")),
    )
    op.create_index(
        "ix_bot_outbox_ready",
        "bot_outbox",
        ["status", "next_retry_at"],
        unique=False,
        postgresql_where=sa.text("status IN ('pending', 'processing')"),
    )
    op.create_index("ix_bot_outbox_event_ref", "bot_outbox", ["event_type", "ref_entity_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_bot_outbox_event_ref", table_name="bot_outbox")
    op.drop_index("ix_bot_outbox_ready", table_name="bot_outbox")
    op.drop_table("bot_outbox")
    op.drop_index("ix_bot_processed_updates_status_updated", table_name="bot_processed_updates")
    op.drop_index("ix_bot_processed_updates_platform_status_update", table_name="bot_processed_updates")
    op.drop_table("bot_processed_updates")
    op.drop_index("ix_bot_conversations_expires_at", table_name="bot_conversations")
    op.drop_table("bot_conversations")
    op.drop_index("ix_bot_link_tokens_guest", table_name="bot_link_tokens")
    op.drop_table("bot_link_tokens")
    op.drop_index("ix_bot_links_guest", table_name="bot_links")
    op.drop_index("uq_bot_links_active_user", table_name="bot_links")
    op.drop_index("uq_bot_links_active_guest", table_name="bot_links")
    op.drop_index("uq_bot_links_active_platform_user_actor", table_name="bot_links")
    op.drop_table("bot_links")

    for table_name in ("wallet_transactions", "audit_logs"):
        op.drop_constraint(op.f(f"ck_{table_name}_actor_type_valid"), table_name, type_="check")
        op.create_check_constraint(
            op.f(f"ck_{table_name}_actor_type_valid"),
            table_name,
            "actor_type IN ('user', 'guest', 'system')",
        )
    op.drop_constraint(
        op.f("ck_payment_submissions_source_valid"), "payment_submissions", type_="check"
    )
    op.drop_column("payment_submissions", "source")
    op.drop_constraint(op.f("ck_registrations_source_valid"), "registrations", type_="check")
    op.create_check_constraint(
        op.f("ck_registrations_source_valid"),
        "registrations",
        "source IN ('public', 'admin')",
    )
