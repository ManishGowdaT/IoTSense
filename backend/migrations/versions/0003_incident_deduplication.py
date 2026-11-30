"""Prevent duplicate incidents for the same evidence key.

Revision ID: 0003_incident_deduplication
Revises: 0002_auth_sessions
"""

from alembic import op

revision = "0003_incident_deduplication"
down_revision = "0002_auth_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_incidents_deduplication_key", "incidents", ["deduplication_key"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_incidents_deduplication_key", "incidents", type_="unique")
