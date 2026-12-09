"""Initialize entry debt for untouched pending registrations of upcoming events.

Revision ID: b5f9d3e721a0
Revises: a4e8c2d610f9
"""

from alembic import op

revision = "b5f9d3e721a0"
down_revision = "a4e8c2d610f9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Serialize with registration/attendance/payment writes during deployment.
    op.execute("LOCK TABLE events, registrations, event_charges IN SHARE ROW EXCLUSIVE MODE")
    op.execute("""
        WITH inserted AS (
            INSERT INTO event_charges (registration_id, type, description, amount, created_by)
            SELECT r.id, 'entry', 'ورودی هشتی', e.entry_fee, NULL
            FROM registrations r JOIN events e ON e.id = r.event_id
            WHERE r.status = 'active' AND r.attendance = 'pending'
              AND NOT e.is_cancelled AND NOT e.is_historical_import AND e.entry_fee > 0
              AND (e.event_date IS NULL
                   OR e.event_date > (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Tehran')::date
                   OR (e.event_date = (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Tehran')::date
                       AND (e.start_time IS NULL OR e.start_time >=
                            (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Tehran')::time)))
              AND NOT EXISTS (SELECT 1 FROM event_charges c WHERE c.registration_id = r.id)
            RETURNING id, registration_id, amount
        )
        INSERT INTO audit_logs (actor_type, action, entity_type, entity_id,
                                after_json, metadata_json)
        SELECT 'system', 'registration.entry_initialized', 'registration', registration_id,
               jsonb_build_object('entry_charge_id', id, 'entry_fee', amount),
               jsonb_build_object('migration', 'b5f9d3e721a0')
        FROM inserted
    """)


def downgrade() -> None:
    # Financial history must not be deleted: payments may already reference these charges.
    pass
