"""Add append-only protocol-linked independent inspection records."""

from alembic import op

revision = "0007_research_inspections"
down_revision = "0006_cleaning_confirmations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE research_inspections (
        id UUID PRIMARY KEY,
        washroom_id UUID NOT NULL REFERENCES washrooms(id) ON DELETE RESTRICT,
        inspector_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
        inspected_at TIMESTAMPTZ NOT NULL,
        protocol_version VARCHAR(64) NOT NULL,
        condition_label VARCHAR(24) NOT NULL,
        blinding_status VARCHAR(24) NOT NULL,
        note TEXT,
        evidence_reference VARCHAR(500),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT ck_research_inspections_label
            CHECK (condition_label IN ('clean', 'moderate', 'dirty')),
        CONSTRAINT ck_research_inspections_blinding
            CHECK (blinding_status IN ('blinded', 'unblinded', 'unknown'))
    )
    """)
    op.create_index(
        "ix_research_inspections_washroom_time",
        "research_inspections",
        ["washroom_id", "inspected_at"],
    )
    op.create_index(
        "ix_research_inspections_inspector_time",
        "research_inspections",
        ["inspector_user_id", "inspected_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_research_inspections_inspector_time", table_name="research_inspections")
    op.drop_index("ix_research_inspections_washroom_time", table_name="research_inspections")
    op.drop_table("research_inspections")
