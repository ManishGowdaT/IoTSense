"""Add idempotent in-app notifications and user preferences.

Revision ID: 0004_in_app_notifications
Revises: 0003_incident_deduplication
"""

from alembic import op

revision = "0004_in_app_notifications"
down_revision = "0003_incident_deduplication"
branch_labels = None
depends_on = None


def _execute_statements(script: str) -> None:
    for statement in script.split(";"):
        if statement.strip():
            op.execute(statement)


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_notification_preferences_user", "notification_preferences",
        ["organization_id", "user_id"],
    )
    _execute_statements("""
    CREATE TABLE notifications (
        id UUID PRIMARY KEY,
        organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
        incident_id UUID REFERENCES incidents(id) ON DELETE RESTRICT,
        event_key VARCHAR(200) NOT NULL,
        title VARCHAR(200) NOT NULL,
        body TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        read_at TIMESTAMPTZ,
        CONSTRAINT uq_notifications_user_event UNIQUE (user_id, event_key)
    );
    CREATE INDEX ix_notifications_user_created ON notifications(user_id, created_at);
    """)


def downgrade() -> None:
    op.execute("DROP TABLE notifications")
    op.drop_constraint(
        "uq_notification_preferences_user", "notification_preferences", type_="unique"
    )
