from __future__ import annotations

import copy
import unittest
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import create_engine, func, select
from sqlalchemy.dialects.postgresql import dialect as postgresql_dialect
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models import Facility, FacilityEnvironmentObservation, Organization
from app.services.environment_persistence import (
    EnvironmentFacilityScopeError,
    persist_environment_snapshot,
    persist_for_configured_facility,
)


class EnvironmentPersistenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.organization_id = uuid4()
        self.other_organization_id = uuid4()
        self.facility_id = uuid4()
        self.db.add_all(
            [
                Organization(id=self.organization_id, name="Org A", status="active"),
                Organization(id=self.other_organization_id, name="Org B", status="active"),
                Facility(
                    id=self.facility_id,
                    organization_id=self.organization_id,
                    name="Facility A",
                    timezone="UTC",
                    status="active",
                ),
            ]
        )
        self.db.commit()
        self.observed_at = datetime(2026, 12, 22, 16, 0, tzinfo=UTC)
        self.snapshot = {
            "weather": {
                "status": "valid",
                "observation": {
                    "source": "open_meteo_weather",
                    "scope": "modeled_outdoor_facility_context",
                    "requested_latitude": 12.9716,
                    "requested_longitude": 77.5946,
                    "provider_grid_latitude": 13.0,
                    "provider_grid_longitude": 77.5,
                    "observed_at": self.observed_at,
                    "retrieved_at": self.observed_at,
                    "provider_interval_seconds": 900,
                    "temperature_c": 27.2,
                    "relative_humidity_percent": 35,
                    "surface_pressure_hpa": 914.2,
                },
            },
            "air_quality": {
                "status": "valid",
                "observation": {
                    "source": "open_meteo_air_quality",
                    "scope": "modeled_outdoor_facility_context",
                    "requested_latitude": 12.9716,
                    "requested_longitude": 77.5946,
                    "provider_grid_latitude": 13.0,
                    "provider_grid_longitude": 77.5,
                    "observed_at": self.observed_at,
                    "retrieved_at": self.observed_at,
                    "provider_interval_seconds": 3600,
                    "metrics": {
                        "pm2_5": {"value": 22.2, "unit": "μg/m³", "quality": "valid"},
                        "pm10": {"value": 28.6, "unit": "μg/m³", "quality": "valid"},
                        "carbon_monoxide": {
                            "value": 376,
                            "unit": "μg/m³",
                            "quality": "valid",
                        },
                        "nitrogen_dioxide": {
                            "value": 10.8,
                            "unit": "μg/m³",
                            "quality": "valid",
                        },
                        "sulphur_dioxide": {
                            "value": 6.6,
                            "unit": "μg/m³",
                            "quality": "valid",
                        },
                        "ozone": {"value": 109, "unit": "μg/m³", "quality": "valid"},
                        "us_aqi": {"value": 118, "unit": "USAQI", "quality": "valid"},
                    },
                },
            },
        }

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def test_persists_external_metrics_with_provider_provenance(self) -> None:
        inserted = persist_environment_snapshot(
            self.db,
            organization_id=self.organization_id,
            facility_id=self.facility_id,
            snapshot=self.snapshot,
        )
        self.db.commit()
        self.assertEqual(inserted, 10)
        rows = list(
            self.db.scalars(
                select(FacilityEnvironmentObservation).order_by(
                    FacilityEnvironmentObservation.provider,
                    FacilityEnvironmentObservation.metric,
                )
            )
        )
        self.assertEqual(len(rows), 10)
        weather = next(row for row in rows if row.metric == "temperature_2m")
        self.assertEqual(weather.provider, "open_meteo_weather")
        self.assertEqual(weather.facility_id, self.facility_id)
        self.assertEqual(weather.scope, "modeled_outdoor_facility_context")
        self.assertEqual(weather.value, Decimal("27.200000"))
        self.assertEqual(weather.unit, "°C")
        self.assertEqual(weather.quality, "valid")
        aq = next(row for row in rows if row.metric == "us_aqi")
        self.assertEqual(aq.unit, "USAQI")

    def test_duplicate_snapshot_is_idempotent(self) -> None:
        first = persist_environment_snapshot(
            self.db,
            organization_id=self.organization_id,
            facility_id=self.facility_id,
            snapshot=self.snapshot,
        )
        second = persist_environment_snapshot(
            self.db,
            organization_id=self.organization_id,
            facility_id=self.facility_id,
            snapshot=self.snapshot,
        )
        self.db.commit()
        count = self.db.scalar(select(func.count()).select_from(FacilityEnvironmentObservation))
        self.assertEqual((first, second, count), (10, 0, 10))

    def test_facility_must_belong_to_explicit_organization_scope(self) -> None:
        with self.assertRaises(EnvironmentFacilityScopeError):
            persist_environment_snapshot(
                self.db,
                organization_id=self.other_organization_id,
                facility_id=self.facility_id,
                snapshot=self.snapshot,
            )
        self.assertEqual(
            self.db.scalar(select(func.count()).select_from(FacilityEnvironmentObservation)), 0
        )

    def test_missing_and_invalid_metrics_are_saved_without_numeric_values(self) -> None:
        self.snapshot["air_quality"]["observation"]["metrics"]["pm2_5"] = {
            "value": None,
            "unit": "μg/m³",
            "quality": "missing",
        }
        self.snapshot["air_quality"]["observation"]["metrics"]["pm10"] = {
            "value": None,
            "unit": "μg/m³",
            "quality": "invalid",
        }
        inserted = persist_environment_snapshot(
            self.db,
            organization_id=self.organization_id,
            facility_id=self.facility_id,
            snapshot=self.snapshot,
        )
        self.db.commit()
        self.assertEqual(inserted, 10)
        for metric, quality in (("pm2_5", "missing"), ("pm10", "invalid")):
            row = self.db.scalar(
                select(FacilityEnvironmentObservation).where(
                    FacilityEnvironmentObservation.metric == metric
                )
            )
            self.assertEqual(row.quality, quality)
            self.assertIsNone(row.value)

    def test_stale_status_preserves_value_and_changes_quality(self) -> None:
        self.snapshot["weather"]["status"] = "stale"
        persist_environment_snapshot(
            self.db,
            organization_id=self.organization_id,
            facility_id=self.facility_id,
            snapshot=self.snapshot,
        )
        self.db.commit()
        row = self.db.scalar(
            select(FacilityEnvironmentObservation).where(
                FacilityEnvironmentObservation.metric == "temperature_2m"
            )
        )
        self.assertEqual(row.quality, "stale")
        self.assertEqual(row.value, Decimal("27.200000"))

    def test_missing_provider_snapshot_is_a_noop(self) -> None:
        inserted = persist_environment_snapshot(
            self.db,
            organization_id=self.organization_id,
            facility_id=self.facility_id,
            snapshot={"weather": {"status": "missing", "observation": None}},
        )
        self.assertEqual(inserted, 0)

    def test_nonfinite_metric_is_rejected_without_persisting(self) -> None:
        snapshot = copy.deepcopy(self.snapshot)
        snapshot["weather"]["observation"]["temperature_c"] = float("nan")
        with self.assertRaises(ValueError):
            persist_environment_snapshot(
                self.db,
                organization_id=self.organization_id,
                facility_id=self.facility_id,
                snapshot=snapshot,
            )
        self.db.rollback()
        self.assertEqual(
            self.db.scalar(select(func.count()).select_from(FacilityEnvironmentObservation)), 0
        )

    def test_configured_facility_helper_derives_organization_scope(self) -> None:
        inserted = persist_for_configured_facility(
            self.db, facility_id=self.facility_id, snapshot=self.snapshot
        )
        self.db.commit()
        self.assertEqual(inserted, 10)

    def test_postgresql_idempotency_statement_compiles(self) -> None:
        statement = (
            postgresql_insert(FacilityEnvironmentObservation)
            .values(
                id=uuid4(),
                facility_id=self.facility_id,
                provider="open_meteo_weather",
                scope="modeled_outdoor_facility_context",
                metric="temperature_2m",
                value=27.2,
                unit="°C",
                quality="valid",
                observed_at=self.observed_at,
                retrieved_at=self.observed_at,
                provider_interval_seconds=900,
                requested_latitude=12.9716,
                requested_longitude=77.5946,
                provider_grid_latitude=13.0,
                provider_grid_longitude=77.5,
            )
            .on_conflict_do_nothing(
                index_elements=["facility_id", "provider", "metric", "observed_at"]
            )
        )
        compiled = str(statement.compile(dialect=postgresql_dialect()))
        self.assertIn(
            "ON CONFLICT (facility_id, provider, metric, observed_at) DO NOTHING", compiled
        )


if __name__ == "__main__":
    unittest.main()
