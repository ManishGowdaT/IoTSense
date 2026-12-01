"""Persist timed washroom alert evaluation state.

Revision ID: 0005_washroom_alert_state
Revises: 0004_in_app_notifications
"""

from alembic import op

revision = "0005_washroom_alert_state"
down_revision = "0004_in_app_notifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE washroom_alert_states (
        id UUID PRIMARY KEY,
        washroom_id UUID NOT NULL REFERENCES washrooms(id) ON DELETE RESTRICT,
        state VARCHAR(32) NOT NULL,
        deterioration_since TIMESTAMPTZ,
        recovery_since TIMESTAMPTZ,
        last_valid_at TIMESTAMPTZ,
        last_transition_at TIMESTAMPTZ NOT NULL,
        incident_id UUID REFERENCES incidents(id) ON DELETE RESTRICT,
        calibration_version VARCHAR(48),
        CONSTRAINT uq_washroom_alert_states_washroom UNIQUE (washroom_id)
    )
    """)
    op.create_index("ix_washroom_alert_states_state", "washroom_alert_states", ["state"])


def downgrade() -> None:
    op.drop_index("ix_washroom_alert_states_state", table_name="washroom_alert_states")
    op.drop_table("washroom_alert_states")
