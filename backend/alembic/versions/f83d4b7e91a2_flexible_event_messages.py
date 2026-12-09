"""Allow free-form event messages and multiple channels per recipient.

Revision ID: f83d4b7e91a2
Revises: d0a6b91e4f23
"""

from alembic import op

revision = "f83d4b7e91a2"
down_revision = "d0a6b91e4f23"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "uq_event_message_deliveries_batch_registration",
        "event_message_deliveries", type_="unique",
    )
    op.create_unique_constraint(
        "uq_event_message_deliveries_batch_registration_channel",
        "event_message_deliveries", ["batch_id", "registration_id", "channel"],
    )
    op.drop_constraint(
        op.f("ck_event_message_deliveries_kind_valid"), "event_message_deliveries", type_="check",
    )
    op.create_check_constraint(
        op.f("ck_event_message_deliveries_kind_valid"), "event_message_deliveries",
        "kind IN ('bill', 'survey', 'combined', 'custom')",
    )
    op.drop_constraint(
        op.f("ck_event_message_deliveries_payload_for_kind"), "event_message_deliveries",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_event_message_deliveries_payload_for_kind"), "event_message_deliveries",
        "(kind IN ('survey', 'custom') OR (finance_snapshot_json IS NOT NULL AND "
        "jsonb_typeof(finance_snapshot_json) = 'object')) AND "
        "(kind IN ('bill', 'custom') OR survey_url_snapshot IS NOT NULL)",
    )


def downgrade() -> None:
    # Historic multi-channel/custom deliveries cannot be represented by the old schema.
    op.drop_constraint(
        op.f("ck_event_message_deliveries_payload_for_kind"), "event_message_deliveries",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_event_message_deliveries_payload_for_kind"), "event_message_deliveries",
        "(kind = 'survey' OR (finance_snapshot_json IS NOT NULL AND "
        "jsonb_typeof(finance_snapshot_json) = 'object')) AND "
        "(kind = 'bill' OR survey_url_snapshot IS NOT NULL)",
    )
    op.drop_constraint(
        op.f("ck_event_message_deliveries_kind_valid"), "event_message_deliveries", type_="check",
    )
    op.create_check_constraint(
        op.f("ck_event_message_deliveries_kind_valid"), "event_message_deliveries",
        "kind IN ('bill', 'survey', 'combined')",
    )
    op.drop_constraint(
        "uq_event_message_deliveries_batch_registration_channel",
        "event_message_deliveries", type_="unique",
    )
    op.create_unique_constraint(
        "uq_event_message_deliveries_batch_registration",
        "event_message_deliveries", ["batch_id", "registration_id"],
    )
