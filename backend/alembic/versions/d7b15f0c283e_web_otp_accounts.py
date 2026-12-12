"""Allow passwordless guests and add short-lived OTP completion grants.

Revision ID: d7b15f0c283e
Revises: c6a04e9b172d
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "d7b15f0c283e"
down_revision = "c6a04e9b172d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("guest_accounts", "password_hash", nullable=True)
    op.add_column("guest_accounts", sa.Column("phone_verified_at", sa.DateTime(timezone=True)))
    op.create_table(
        "auth_otp_grants",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("phone", sa.String(11), nullable=False),
        sa.Column("browser_key", sa.String(64), nullable=False),
        sa.Column("purpose", sa.String(24), nullable=False),
        sa.Column(
            "account_id", sa.BigInteger(), sa.ForeignKey("guest_accounts.id", ondelete="RESTRICT")
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "purpose IN ('access', 'password_reset', 'set_password')",
            name="ck_auth_otp_grants_purpose_valid",
        ),
    )
    op.create_index("ix_auth_otp_grants_expires", "auth_otp_grants", ["expires_at"])


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text("SELECT count(*) FROM guest_accounts WHERE password_hash IS NULL")
    ):
        raise RuntimeError("Cannot downgrade while passwordless guest accounts exist")
    op.drop_index("ix_auth_otp_grants_expires", table_name="auth_otp_grants")
    op.drop_table("auth_otp_grants")
    op.drop_column("guest_accounts", "phone_verified_at")
    op.alter_column("guest_accounts", "password_hash", nullable=False)
