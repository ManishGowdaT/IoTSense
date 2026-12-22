import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.api.dashboard import dashboard_summary
from app.api.washrooms import get_washroom_history, live_washrooms
from app.db.base import Base
from app.models import (
    Device,
    Facility,
    FacilityEnvironmentObservation,
    HygieneScore,
    Incident,
    Organization,
    ScoreInput,
    SensorReading,
    TelemetryEvent,
    Washroom,
)


class LiveWashroomReadTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.org_id = uuid4()
        org = Organization(id=self.org_id, name="Aster Campus")
        facility = Facility(id=uuid4(), organization_id=self.org_id, name="Main building", status="active")
        self.facility_id = facility.id
        room = Washroom(id=uuid4(), facility_id=facility.id, name="Washroom 1", location_label="North Wing", status="active")
        device = Device(id=uuid4(), washroom_id=room.id, name="ESP32", device_key_hash="x" * 64, status="online", firmware_version="0.2.0", last_seen_at=datetime.now(UTC))
        event = TelemetryEvent(id=uuid4(), device_id=device.id, sequence=5, observed_at=datetime.now(UTC),
                               firmware_version="0.2.0", source_mode="live_hardware", payload_hash="a" * 64, validation_result="accepted")
        self.room_id, self.device_id, self.event_id = room.id, device.id, event.id
        reading = SensorReading(id=uuid4(), telemetry_event_id=event.id, sensor_id=None, sensor_key="mq3",
                                metric="analog_raw", raw_value=Decimal("738"), normalized_value=None,
                                unit="count", quality="uncalibrated", observed_at=event.observed_at, metadata_json={})
        score = HygieneScore(id=uuid4(), washroom_id=room.id, value=74, classification="moderate",
                             algorithm_version="hygiene-v1", quality="provisional", source_mode="live_hardware",
                             calculated_at=event.observed_at, explanation=["Persisted calculation"])
        incident = Incident(id=uuid4(), washroom_id=room.id, incident_type="gas_indicator", title="Stored test incident",
                            severity="medium", status="open", opened_at=event.observed_at, source_mode="live_hardware")
        other_org = Organization(id=uuid4(), name="Other organization")
        other_facility = Facility(id=uuid4(), organization_id=other_org.id, name="Other facility", status="active")
        other_room = Washroom(id=uuid4(), facility_id=other_facility.id, name="Washroom 1", status="active")
        self.other_room_id = other_room.id
        other_incident = Incident(id=uuid4(), washroom_id=other_room.id, incident_type="sample", title="Other tenant incident",
                                  severity="low", status="open", opened_at=datetime.now(UTC), source_mode="sample")
        self.db.add_all([org, facility, room, device, event, reading, score, incident,
                         other_org, other_facility, other_room, other_incident])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def auth(self, organization_id, role="facility_admin"):
        return SimpleNamespace(user=SimpleNamespace(organization_id=organization_id, role=role))

    def test_snapshot_is_scoped_and_returns_exact_persisted_reading_and_score(self):
        result = live_washrooms(self.db, self.auth(self.org_id))
        self.assertEqual([item["washroom_id"] for item in result["items"]], [str(self.room_id)])
        room = result["items"][0]
        self.assertEqual(room["latest"]["event_id"], str(self.event_id))
        self.assertEqual(room["latest"]["readings"][0]["value"], 738.0)
        self.assertEqual(room["latest"]["readings"][0]["quality"], "uncalibrated")
        self.assertEqual(room["hygiene_score"]["value"], 74)

    def test_snapshot_exposes_grouped_score_channel_contributions(self):
        score = self.db.scalar(select(HygieneScore).where(HygieneScore.washroom_id == self.room_id))
        reading = SensorReading(
            id=uuid4(), telemetry_event_id=self.event_id, sensor_id=None, sensor_key="mq135",
            metric="relative_index", raw_value=Decimal("30"), normalized_value=None,
            unit="1", quality="uncalibrated", observed_at=score.calculated_at, metadata_json={},
        )
        self.db.add(reading)
        self.db.flush()
        self.db.add(ScoreInput(
            id=uuid4(), hygiene_score_id=score.id, sensor_reading_id=reading.id,
            contribution=Decimal("20"), weight=Decimal("0.4"),
            explanation="mq135.relative_index test contribution",
        ))
        self.db.commit()

        result = live_washrooms(self.db, self.auth(self.org_id))
        channel = result["items"][0]["hygiene_score"]["channel_contributions"][0]
        self.assertEqual(channel["sensor_key"], "mq135")
        self.assertEqual(channel["metric"], "relative_index")
        self.assertAlmostEqual(channel["weight"], 0.4)
        self.assertAlmostEqual(channel["normalized_risk"], 50)
        self.assertEqual(channel["sample_count"], 1)

    def test_snapshot_separates_modeled_outdoor_context_from_local_sensor_causes(self):
        now = datetime.now(UTC)
        outside = FacilityEnvironmentObservation(
            id=uuid4(),
            facility_id=self.facility_id,
            provider="open_meteo_air_quality",
            scope="modeled_outdoor_facility_context",
            metric="us_aqi",
            value=Decimal("140"),
            unit="AQI",
            quality="valid",
            observed_at=now,
            retrieved_at=now,
            provider_interval_seconds=3600,
            requested_latitude=Decimal("12.97"),
            requested_longitude=Decimal("77.59"),
            provider_grid_latitude=Decimal("12.97"),
            provider_grid_longitude=Decimal("77.59"),
        )
        self.db.add(outside)
        self.db.commit()

        room = live_washrooms(self.db, self.auth(self.org_id))["items"][0]
        causes = room["cause_indicators"]
        self.assertEqual(causes["local_indicators"], [])
        self.assertEqual(causes["external_context"][0]["evidence_ids"], [str(outside.id)])
        self.assertEqual(causes["external_context"][0]["scope"], "modeled_outdoor_facility_context")
        self.assertIn("not evidence of indoor", causes["external_context"][0]["interpretation"])
        self.assertTrue(any(item["key"].startswith("mq3_") for item in causes["data_quality"]))

    def test_super_admin_can_view_multiple_organizations(self):
        result = live_washrooms(self.db, self.auth(None, "super_admin"))
        self.assertEqual({item["washroom_id"] for item in result["items"]}, {str(self.room_id), str(self.other_room_id)})

    def test_dashboard_summary_uses_scoped_persisted_scores_devices_and_sources(self):
        result = dashboard_summary(self.db, self.auth(self.org_id))
        self.assertEqual(result["washroom_count"], 1)
        self.assertEqual(result["active_alert_count"], 1)
        self.assertEqual(result["source_state"], "live_hardware")
        self.assertEqual(result["washrooms"][0]["status"], "moderate")
        self.assertEqual(result["washrooms"][0]["active_alert_count"], 1)
        self.assertTrue(result["washrooms"][0]["device_online"])

    def test_delayed_event_does_not_revive_old_readings_or_score(self):
        event = self.db.get(TelemetryEvent, self.event_id)
        event.observed_at = datetime.now(UTC) - timedelta(hours=1)
        self.db.commit()
        auth = self.auth(self.org_id)
        room = live_washrooms(self.db, auth)["items"][0]
        self.assertEqual(room["latest"]["readings"][0]["quality"], "stale")
        self.assertIsNone(room["hygiene_score"])
        summary = dashboard_summary(self.db, auth)
        self.assertEqual(summary["source_state"], "stale")
        self.assertTrue(summary["washrooms"][0]["device_reporting"])
        self.assertEqual(summary["washrooms"][0]["status"], "unknown")

    def test_dashboard_summary_does_not_leak_another_organization(self):
        result = dashboard_summary(self.db, self.auth(uuid4()))
        self.assertEqual(result["washroom_count"], 0)
        self.assertEqual(result["active_alert_count"], 0)
        self.assertEqual(result["washrooms"], [])
        self.assertEqual(result["source_state"], "unavailable")

    def test_dashboard_facility_filter_is_applied_to_rooms_and_alert_scope(self):
        result = dashboard_summary(self.db, self.auth(self.org_id), self.facility_id)
        self.assertEqual(result["washroom_count"], 1)
        self.assertEqual(result["washrooms"][0]["facility_id"], str(self.facility_id))
        self.assertEqual(live_washrooms(self.db, self.auth(self.org_id), uuid4())["items"], [])

    def test_sample_records_never_replace_live_readings_scores_or_alerts(self):
        now = datetime.now(UTC) + timedelta(seconds=1)
        sample_event = TelemetryEvent(id=uuid4(), device_id=self.device_id, sequence=99, observed_at=now,
                                      firmware_version="sample", source_mode="sample", payload_hash="b" * 64,
                                      validation_result="accepted")
        sample_reading = SensorReading(id=uuid4(), telemetry_event_id=sample_event.id, sensor_id=None,
                                       sensor_key="mq3", metric="analog_raw", raw_value=Decimal("4095"),
                                       normalized_value=None, unit="count", quality="valid",
                                       observed_at=now, metadata_json={})
        sample_score = HygieneScore(id=uuid4(), washroom_id=self.room_id, value=99, classification="clean",
                                    algorithm_version="sample", quality="valid", source_mode="sample",
                                    calculated_at=now, explanation=[])
        sample_incident = Incident(id=uuid4(), washroom_id=self.room_id, incident_type="sample", title="Sample alert",
                                   severity="high", status="open", opened_at=now, source_mode="sample")
        self.db.add_all([sample_event, sample_reading, sample_score, sample_incident])
        self.db.commit()

        snapshot = live_washrooms(self.db, self.auth(self.org_id))["items"][0]
        summary = dashboard_summary(self.db, self.auth(self.org_id))
        self.assertEqual(snapshot["latest"]["event_id"], str(self.event_id))
        self.assertEqual(snapshot["hygiene_score"]["value"], 74)
        self.assertEqual(summary["active_alert_count"], 1)
        self.assertEqual(summary["washrooms"][0]["score"]["value"], 74)

    def test_user_without_organization_gets_empty_snapshot(self):
        result = live_washrooms(self.db, self.auth(None))
        self.assertEqual(result["items"], [])

    def test_history_is_time_bounded_paginated_and_tenant_scoped(self):
        now = datetime.now(UTC)
        result = get_washroom_history(
            self.room_id, now - timedelta(minutes=1), now + timedelta(minutes=1),
            1, 1, self.auth(self.org_id), self.db,
        )
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["value"], 738.0)
        self.assertEqual(result["items"][0]["quality"], "uncalibrated")
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["accepted_telemetry_events"], 1)
        self.assertEqual(result["events_without_observations"], 0)
        self.assertEqual(result["denominators"][0]["record_count"], 1)
        with self.assertRaises(Exception) as error:
            get_washroom_history(
                self.other_room_id, now - timedelta(minutes=1), now + timedelta(minutes=1),
                1, 100, self.auth(self.org_id), self.db,
            )
        self.assertEqual(getattr(error.exception, "status_code", None), 404)

    def test_history_pagination_has_stable_tie_breakers_and_source_denominators(self):
        score = self.db.scalar(select(HygieneScore).where(HygieneScore.washroom_id == self.room_id))
        tied = [
            SensorReading(
                id=uuid4(), telemetry_event_id=self.event_id, sensor_id=None,
                sensor_key="bme680", metric="temperature_c", raw_value=Decimal("24.5"),
                normalized_value=None, unit="Cel", quality="valid",
                observed_at=score.calculated_at, metadata_json={},
            )
            for _ in range(2)
        ]
        simulation_event = TelemetryEvent(
            id=uuid4(), device_id=self.device_id, sequence=6, observed_at=score.calculated_at,
            firmware_version="sample", source_mode="simulation", payload_hash="d" * 64,
            validation_result="accepted",
        )
        simulation_reading = SensorReading(
            id=uuid4(), telemetry_event_id=simulation_event.id, sensor_key="mq3",
            metric="analog_raw", raw_value=Decimal("900"), normalized_value=None, unit="count",
            quality="valid", observed_at=score.calculated_at, metadata_json={},
        )
        self.db.add_all([*tied, simulation_event, simulation_reading])
        self.db.commit()
        observed = score.calculated_at.replace(tzinfo=UTC) if score.calculated_at.tzinfo is None else score.calculated_at
        start, end = observed - timedelta(minutes=1), observed + timedelta(minutes=1)
        first = get_washroom_history(
            self.room_id, start, end, 1, 1, self.auth(self.org_id), self.db
        )
        first_again = get_washroom_history(
            self.room_id, start, end, 1, 1, self.auth(self.org_id), self.db
        )
        second = get_washroom_history(
            self.room_id, start, end, 2, 1, self.auth(self.org_id), self.db
        )
        self.assertEqual(first["items"][0]["reading_id"], first_again["items"][0]["reading_id"])
        self.assertNotEqual(first["items"][0]["reading_id"], second["items"][0]["reading_id"])
        self.assertEqual(first["total"], 3)
        self.assertEqual(first["accepted_telemetry_events"], 1)
        all_sources = get_washroom_history(
            self.room_id, start, end, 1, 10, self.auth(self.org_id), self.db, "all"
        )
        self.assertEqual(all_sources["total"], 4)
        self.assertEqual({row["source_mode"] for row in all_sources["denominators"]}, {"live_hardware", "simulation"})


if __name__ == "__main__":
    unittest.main()
