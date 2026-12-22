"""Persist external facility observations separately from device telemetry."""

from alembic import op

revision = "0008_facility_environment_observations"
down_revision = "0007_research_inspections"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE facility_environment_observations (
        id UUID NOT NULL,
        facility_id UUID NOT NULL,
        provider VARCHAR(64) NOT NULL,
        scope VARCHAR(64) NOT NULL,
        metric VARCHAR(64) NOT NULL,
        value NUMERIC(20, 6),
        unit VARCHAR(32) NOT NULL,
        quality VARCHAR(24) NOT NULL,
        observed_at TIMESTAMPTZ NOT NULL,
        retrieved_at TIMESTAMPTZ NOT NULL,
        provider_interval_seconds INTEGER NOT NULL,
        requested_latitude NUMERIC(9, 6) NOT NULL,
        requested_longitude NUMERIC(9, 6) NOT NULL,
        provider_grid_latitude NUMERIC(9, 6) NOT NULL,
        provider_grid_longitude NUMERIC(9, 6) NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT pk_facility_environment_observations PRIMARY KEY (id),
        CONSTRAINT fk_facility_environment_observations_facility_id_facilities
            FOREIGN KEY (facility_id) REFERENCES facilities(id) ON DELETE RESTRICT,
        CONSTRAINT uq_facility_environment_provider_metric_time
            UNIQUE (facility_id, provider, metric, observed_at),
        CONSTRAINT ck_facility_environment_observations_provider
            CHECK (provider IN ('open_meteo_weather', 'open_meteo_air_quality')),
        CONSTRAINT ck_facility_environment_observations_scope
            CHECK (scope = 'modeled_outdoor_facility_context'),
        CONSTRAINT ck_facility_environment_observations_quality
            CHECK (quality IN ('valid', 'missing', 'invalid', 'stale')),
        CONSTRAINT ck_facility_environment_observations_quality_value
            CHECK ((quality IN ('valid', 'stale') AND value IS NOT NULL) OR
                   (quality IN ('missing', 'invalid') AND value IS NULL)),
        CONSTRAINT ck_facility_environment_observations_interval
            CHECK (provider_interval_seconds > 0)
    )
    """)
    op.create_index(
        "ix_facility_environment_facility_observed",
        "facility_environment_observations",
        ["facility_id", "observed_at"],
    )
    op.create_index(
        "ix_facility_environment_provider_observed",
        "facility_environment_observations",
        ["provider", "observed_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_facility_environment_provider_observed",
        table_name="facility_environment_observations",
    )
    op.drop_index(
        "ix_facility_environment_facility_observed",
        table_name="facility_environment_observations",
    )
    op.drop_table("facility_environment_observations")
