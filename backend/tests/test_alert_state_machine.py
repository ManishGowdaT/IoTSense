import hashlib
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models import (
    AlertEvent,
    Device,
    Facility,
    Incident,
    Organization,
    Sensor,
    SensorReading,
    TelemetryEvent,
    Washroom,
    WashroomAlertState,
)
from app.services.alert_state_machine import mark_stale_alert_states, process_alert_state


class AlertStateMachineTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, expire_on_commit=False)
        org = Organization(id=uuid4(), name="Org", status="active")
        facility = Facility(id=uuid4(), organization_id=org.id, name="Facility", status="active")
        self.room = Washroom(
            id=uuid4(), facility_id=facility.id, name="Room", status="active",
            capability_state="unverified",
        )
        self.device = Device(
            id=uuid4(), washroom_id=self.room.id, name="Device",
            device_key_hash=hashlib.sha256(b"key").hexdigest(), status="online",
        )
        self.sensor = Sensor(
            id=uuid4(), device_id=self.device.id, sensor_key="mq135", model="test",
            sensor_type="MQ-135", status="unverified", interface_metadata={},
            calibration_metadata={
                "calibration_version": "site-v1", "baseline_index": 10,
                "attention_index": 50, "alert_index": 40,
                "alert_severity": "high",
                "approval": {
                    "status": "approved", "approved_by": "reviewer",
                    "approved_at": "2026-11-30T12:00:00Z",
                },
            },
        )
        self.db.add_all([org, facility, self.room, self.device, self.sensor])
        self.db.commit()
        self.base = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
        self.sequence = 0

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def emit(
        self,
        offset: int,
        value: int = 50,
        quality: str = "uncalibrated",
        source_mode: str = "live_hardware",
        validation_result: str = "accepted",
    ):
        observed = self.base + timedelta(seconds=offset)
        event = TelemetryEvent(
            id=uuid4(), device_id=self.device.id, sequence=self.sequence,
            observed_at=observed, firmware_version="test", source_mode=source_mode,
            payload_hash=f"{self.sequence:064x}", validation_result=validation_result,
        )
        reading = SensorReading(
            id=uuid4(), telemetry_event_id=event.id, sensor_id=self.sensor.id,
            sensor_key="mq135", metric="relative_index", raw_value=Decimal(value),
            unit="1", quality=quality, observed_at=observed, metadata_json={},
        )
        self.sequence += 1
        self.db.add_all([event, reading])
        self.db.flush()
        transition = process_alert_state(self.db, washroom_id=self.room.id, now=observed)
        self.db.commit()
        return transition

    def test_deterioration_persists_across_session_restart_and_deduplicates(self):
        self.assertEqual(self.emit(0).state, "deterioration_pending")
        for offset in range(10, 70, 10):
            self.emit(offset)
        state_id = self.db.scalar(select(WashroomAlertState.id))
        self.db.close()
        self.db = Session(self.engine, expire_on_commit=False)
        self.assertEqual(self.db.get(WashroomAlertState, state_id).state, "deterioration_pending")

        for offset in range(70, 120, 10):
            result = self.emit(offset)
            self.assertFalse(result.opened)
        opened = self.emit(120)
        self.assertTrue(opened.opened)
        self.assertEqual(opened.state, "active")
        self.assertEqual(self.db.scalar(select(func.count()).select_from(Incident)), 1)

        duplicate_evaluation = process_alert_state(
            self.db, washroom_id=self.room.id, now=self.base + timedelta(seconds=121)
        )
        self.db.commit()
        self.assertFalse(duplicate_evaluation.opened)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(Incident)), 1)

    def test_invalid_input_makes_unavailable_and_breaks_deterioration_continuity(self):
        self.emit(0)
        self.emit(10)
        self.assertEqual(self.emit(20, quality="invalid").state, "unavailable")
        for offset in range(30, 150, 10):
            result = self.emit(offset)
            self.assertFalse(result.opened)
        self.assertTrue(self.emit(150).opened)

    def test_recovery_requires_120_seconds_and_stale_sweep_keeps_incident_open(self):
        for offset in range(0, 130, 10):
            self.emit(offset)
        incident = self.db.scalar(select(Incident))
        self.assertIsNotNone(incident)
        self.assertEqual(self.emit(130, value=20).state, "recovery_pending")
        for offset in range(140, 250, 10):
            self.emit(offset, value=20)
        self.assertEqual(incident.status, "open")
        recovered = self.emit(250, value=20)
        self.assertEqual(recovered.state, "normal")
        self.assertEqual(incident.status, "resolved")
        self.assertTrue(
            self.db.scalar(
                select(AlertEvent.id).where(
                    AlertEvent.incident_id == incident.id, AlertEvent.event_type == "recovered"
                )
            )
        )

        # A new pending alert becomes unavailable when its signal goes silent.
        self.emit(260)
        count = mark_stale_alert_states(self.db, now=self.base + timedelta(seconds=561))
        self.assertEqual(count, 1)
        state = self.db.scalar(select(WashroomAlertState))
        self.assertEqual(state.state, "unavailable")

    def test_links_open_incident_created_before_state_machine_migration(self):
        legacy = Incident(
            id=uuid4(), washroom_id=self.room.id, incident_type="mq135_relative_index",
            title="Existing live incident", severity="high", status="open",
            opened_at=self.base, source_mode="live_hardware",
        )
        self.db.add(legacy)
        self.db.commit()
        self.assertEqual(self.emit(0).state, "active")
        self.assertEqual(self.db.scalar(select(func.count()).select_from(Incident)), 1)

    def test_unavailable_evidence_never_resolves_an_active_incident(self):
        for offset in range(0, 130, 10):
            self.emit(offset)
        incident = self.db.scalar(select(Incident))
        self.assertEqual(incident.status, "open")
        self.assertEqual(self.emit(130, quality="invalid").state, "unavailable")
        self.assertEqual(incident.status, "open")
        self.assertIsNotNone(
            self.db.scalar(
                select(AlertEvent.id).where(
                    AlertEvent.incident_id == incident.id,
                    AlertEvent.event_type == "unavailable",
                )
            )
        )

    def test_simulated_input_and_missing_calibration_cannot_open_incidents(self):
        self.assertEqual(self.emit(0, source_mode="simulation").state, "unavailable")
        self.sensor.calibration_metadata = {}
        self.db.commit()
        self.assertEqual(self.emit(10).state, "unavailable")
        self.assertEqual(self.db.scalar(select(func.count()).select_from(Incident)), 0)

    def test_rejected_live_event_cannot_drive_alert_state(self):
        rejected = self.emit(0, validation_result="rejected")
        self.assertEqual(rejected.state, "unavailable")
        self.assertEqual(self.db.scalar(select(func.count()).select_from(Incident)), 0)

    def test_calibration_version_change_restarts_deterioration_continuity(self):
        self.emit(0)
        self.emit(10)
        self.sensor.calibration_metadata = {
            **self.sensor.calibration_metadata,
            "calibration_version": "site-v2",
        }
        self.db.commit()

        self.assertEqual(self.emit(20).state, "deterioration_pending")
        state = self.db.scalar(select(WashroomAlertState))
        restarted_at = state.deterioration_since
        if restarted_at.tzinfo is None:
            restarted_at = restarted_at.replace(tzinfo=UTC)
        self.assertEqual(restarted_at, self.base + timedelta(seconds=20))
        for offset in range(30, 140, 10):
            self.assertFalse(self.emit(offset).opened)
        self.assertTrue(self.emit(140).opened)


if __name__ == "__main__":
    unittest.main()
