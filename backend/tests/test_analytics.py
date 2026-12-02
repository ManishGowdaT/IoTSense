import asyncio
import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.analytics import analytics, export_analytics_csv
from app.api.auth import AuthContext
from app.db.base import Base
from app.models import (
    AlertEvent,
    CleaningTask,
    Device,
    Facility,
    Incident,
    Organization,
    SensorReading,
    TelemetryEvent,
    User,
    UserSession,
    Washroom,
)


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        now = datetime.now(UTC).replace(microsecond=0)
        self.start = now - timedelta(hours=3)
        org = Organization(id=uuid4(), name="Org", status="active")
        facility = Facility(
            id=uuid4(), organization_id=org.id, name="Facility", timezone="UTC", status="active"
        )
        room = Washroom(
            id=uuid4(),
            facility_id=facility.id,
            name="Washroom 1",
            status="active",
            capability_state="unverified",
        )
        user = User(
            id=uuid4(),
            organization_id=org.id,
            email_normalized="viewer@example.com",
            display_name="Viewer",
            role="viewer",
            status="active",
        )
        device = Device(
            id=uuid4(),
            washroom_id=room.id,
            name="Device",
            device_key_hash="a" * 64,
            status="online",
        )
        event = TelemetryEvent(
            id=uuid4(),
            device_id=device.id,
            sequence=1,
            observed_at=now - timedelta(minutes=20),
            firmware_version="0.2.0",
            source_mode="live_hardware",
            payload_hash="b" * 64,
            validation_result="accepted",
        )
        reading = SensorReading(
            id=uuid4(),
            telemetry_event_id=event.id,
            sensor_key="mq135",
            metric="analog_raw",
            raw_value=512,
            normalized_value=None,
            unit="count",
            quality="uncalibrated",
            observed_at=event.observed_at,
            metadata_json={},
        )
        self.db.add_all([org, facility, room, user, device, event, reading])
        self.db.commit()
        self.room_id = room.id
        self.auth = AuthContext(
            user,
            UserSession(
                id=uuid4(),
                user_id=user.id,
                token_hash="c",
                csrf_token_hash="d",
                expires_at=now + timedelta(hours=1),
            ),
        )
        self.end = now + timedelta(minutes=1)

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_report_preserves_source_quality_units_and_utc_bucket(self):
        result = analytics(
            self.start,
            self.end,
            "1h",
            None,
            self.room_id,
            "live_hardware",
            1,
            100,
            self.auth,
            self.db,
        )
        self.assertEqual(result["timezone"], "UTC")
        self.assertEqual(result["points"][0]["metric"], "mq135.analog_raw")
        self.assertEqual(result["points"][0]["value"], 512)
        self.assertEqual(result["points"][0]["unit"], "count")
        self.assertEqual(result["points"][0]["quality"], "uncalibrated")
        self.assertEqual(result["points"][0]["source_mode"], "live_hardware")
        self.assertIsNotNone(result["points"][0]["washroom_id"])
        self.assertEqual(result["summary"]["devices_with_telemetry"], 1)
        self.assertEqual(result["summary"]["observation_records"], 1)
        self.assertEqual(result["summary"]["observation_denominators"], [
            {"source_mode": "live_hardware", "quality": "uncalibrated", "record_count": 1}
        ])
        self.assertEqual(result["summary"]["accepted_telemetry_events"], 1)
        self.assertEqual(result["summary"]["events_without_observations"], 0)

    def test_report_exposes_event_gaps_in_observation_denominators(self):
        device = self.db.query(Device).one()
        self.db.add(
            TelemetryEvent(
                id=uuid4(), device_id=device.id, sequence=2,
                observed_at=self.start + timedelta(minutes=10), firmware_version="0.2.0",
                source_mode="live_hardware", payload_hash="c" * 64, validation_result="accepted",
            )
        )
        self.db.commit()
        result = analytics(
            self.start, self.end, "1h", None, self.room_id, "live_hardware", 1, 100,
            self.auth, self.db,
        )
        self.assertEqual(result["summary"]["accepted_telemetry_events"], 2)
        self.assertEqual(result["summary"]["events_with_observations"], 1)
        self.assertEqual(result["summary"]["events_without_observations"], 1)
        self.assertEqual(result["summary"]["event_observation_coverage_percent"], 50.0)

    def test_csv_export_contains_provenance_columns(self):
        response = export_analytics_csv(
            self.start,
            self.end,
            "1h",
            None,
            self.room_id,
            "live_hardware",
            self.auth,
            self.db,
        )

        async def collect_body():
            return "".join([chunk async for chunk in response.body_iterator])

        body = asyncio.run(collect_body())
        self.assertIn(
            "observed_at_utc,washroom_id,metric,value,unit,quality,source_mode,sample_count", body
        )
        self.assertIn("mq135.analog_raw,512.0,count,uncalibrated,live_hardware,1", body)

    def test_analytics_rejects_unbounded_or_naive_time_ranges(self):
        with self.assertRaises(HTTPException):
            analytics(
                self.start,
                self.start + timedelta(days=32),
                "1h",
                None,
                None,
                None,
                1,
                100,
                self.auth,
                self.db,
            )
        with self.assertRaises(HTTPException):
            analytics(
                self.start.replace(tzinfo=None),
                self.end,
                "1h",
                None,
                None,
                None,
                1,
                100,
                self.auth,
                self.db,
            )

    def test_report_computes_incident_response_and_cleaning_duration(self):
        opened = datetime.now(UTC) - timedelta(minutes=15)
        incident = Incident(
            id=uuid4(),
            washroom_id=self.room_id,
            incident_type="test",
            title="Test incident",
            severity="medium",
            status="acknowledged",
            opened_at=opened,
            source_mode="live_hardware",
        )
        acknowledged = opened + timedelta(minutes=2)
        self.db.add(incident)
        self.db.flush()
        self.db.add(
            AlertEvent(
                id=uuid4(),
                incident_id=incident.id,
                event_type="acknowledged",
                occurred_at=acknowledged,
            )
        )
        created = datetime.now(UTC) - timedelta(minutes=8)
        task = CleaningTask(
            id=uuid4(),
            washroom_id=self.room_id,
            title="Task",
            status="completed",
            created_at=created,
            started_at=created + timedelta(minutes=1),
            completed_at=created + timedelta(minutes=6),
        )
        self.db.add(task)
        self.db.commit()
        report = analytics(
            self.start,
            self.end,
            "1h",
            None,
            self.room_id,
            "live_hardware",
            1,
            100,
            self.auth,
            self.db,
        )
        self.assertEqual(report["summary"]["average_incident_response_seconds"], 120.0)
        self.assertEqual(report["summary"]["average_cleaning_task_seconds"], 300.0)


if __name__ == "__main__":
    unittest.main()
