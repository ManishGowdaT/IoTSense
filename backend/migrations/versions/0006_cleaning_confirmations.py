"""Record independent cleaning inspections."""

from alembic import op

revision = "0006_cleaning_confirmations"
down_revision = "0005_washroom_alert_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE cleaning_confirmations (
        id UUID PRIMARY KEY,
        task_id UUID NOT NULL REFERENCES cleaning_tasks(id) ON DELETE RESTRICT,
        washroom_id UUID NOT NULL REFERENCES washrooms(id) ON DELETE RESTRICT,
        verifier_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
        outcome VARCHAR(24) NOT NULL,
        confirmed_at TIMESTAMPTZ NOT NULL,
        note TEXT NOT NULL,
        evidence_reference VARCHAR(500),
        CONSTRAINT ck_cleaning_confirmations_outcome
            CHECK (outcome IN ('confirmed', 'rework_required'))
    )
    """)
    op.create_index(
        "ix_cleaning_confirmations_washroom_confirmed",
        "cleaning_confirmations",
        ["washroom_id", "confirmed_at"],
    )
    op.create_index(
        "ix_cleaning_confirmations_task_confirmed",
        "cleaning_confirmations",
        ["task_id", "confirmed_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_cleaning_confirmations_task_confirmed", table_name="cleaning_confirmations")
    op.drop_index(
        "ix_cleaning_confirmations_washroom_confirmed", table_name="cleaning_confirmations"
    )
    op.drop_table("cleaning_confirmations")
