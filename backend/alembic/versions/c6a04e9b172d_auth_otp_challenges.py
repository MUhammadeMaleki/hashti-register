"""Add durable OTP challenges and rate buckets.

Revision ID: c6a04e9b172d
Revises: b5f9d3e721a0
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "c6a04e9b172d"
down_revision = "b5f9d3e721a0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "auth_otp_challenges",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("phone_key", sa.String(64), nullable=False),
        sa.Column("browser_key", sa.String(64), nullable=False),
        sa.Column("purpose", sa.String(24), nullable=False),
        sa.Column("code_mac", sa.String(64), nullable=False),
        sa.Column("key_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("status", sa.String(12), server_default="pending", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "purpose IN ('access', 'password_reset', 'set_password')",
            name=op.f("ck_auth_otp_challenges_purpose_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'uncertain', 'failed')",
            name=op.f("ck_auth_otp_challenges_status_valid"),
        ),
        sa.CheckConstraint(
            "attempts >= 0 AND attempts <= 5", name=op.f("ck_auth_otp_challenges_attempts_valid")
        ),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_auth_otp_challenges_expiry_valid")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_otp_challenges")),
    )
    op.create_index(
        "ix_auth_otp_challenges_phone_purpose_created",
        "auth_otp_challenges",
        ["phone_key", "purpose", "created_at"],
    )
    op.create_table(
        "auth_otp_rate_buckets",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("scope", sa.String(20), nullable=False),
        sa.Column("subject_key", sa.String(64), nullable=False),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "scope IN ('phone_hour', 'phone_day', 'origin_hour')",
            name=op.f("ck_auth_otp_rate_buckets_scope_valid"),
        ),
        sa.CheckConstraint("count > 0", name=op.f("ck_auth_otp_rate_buckets_count_positive")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_otp_rate_buckets")),
        sa.UniqueConstraint(
            "scope", "subject_key", "window_started_at", name=op.f("uq_auth_otp_rate_buckets_scope")
        ),
    )


def downgrade() -> None:
    op.drop_table("auth_otp_rate_buckets")
    op.drop_index("ix_auth_otp_challenges_phone_purpose_created", table_name="auth_otp_challenges")
    op.drop_table("auth_otp_challenges")
