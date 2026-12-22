import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.api.auth import AuthContext
from app.api.operations import (
    CleaningConfirmationRequest,
    CreateTaskRequest,
    _incident_action,
    _task_mutation,
    cleaning_recovery,
    confirm_cleaning,
    create_task,
    get_task,
)
from app.db.base import Base
from app.models import (
    AlertEvent,
    AuditLog,
    CleaningEvent,
    CleaningTask,
    Device,
    Facility,
    HygieneScore,
    Incident,
    Organization,
    Sensor,
    SensorReading,
    TelemetryEvent,
    User,
    UserSession,
    Washroom,
)


class OperationsLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        organization = Organization(id=uuid4(), name="Org", status="active")
        facility = Facility(
            id=uuid4(),
            organization_id=organization.id,
            name="Facility",
            timezone="UTC",
            status="active",
        )
        self.room = Washroom(
            id=uuid4(),
            facility_id=facility.id,
            name="North Wing Washroom 1",
            status="active",
            capability_state="unverified",
        )
        self.admin = User(
            id=uuid4(),
            organization_id=organization.id,
            email_normalized="admin@example.com",
            display_name="Admin",
            role="facility_admin",
            status="active",
        )
        self.staff = User(
            id=uuid4(),
            organization_id=organization.id,
            email_normalized="staff@example.com",
            display_name="Staff",
            role="maintenance_staff",
            status="active",
        )
        self.admin_auth = AuthContext(
            self.admin,
            UserSession(
                id=uuid4(),
                user_id=self.admin.id,
                token_hash="a",
                csrf_token_hash="b",
                expires_at=datetime.now(UTC),
            ),
        )
        self.staff_auth = AuthContext(
            self.staff,
            UserSession(
                id=uuid4(),
                user_id=self.staff.id,
                token_hash="c",
                csrf_token_hash="d",
                expires_at=datetime.now(UTC),
            ),
        )
        self.db.add_all([organization, facility, self.room, self.admin, self.staff])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_incident_acknowledge_resolve_records_events_and_audit(self):
        incident = Incident(
            id=uuid4(),
            washroom_id=self.room.id,
            incident_type="mq135_relative_index",
            title="Elevated calibrated index",
            severity="high",
            status="open",
            opened_at=datetime.now(UTC),
            source_mode="live_hardware",
        )
        self.db.add(incident)
        self.db.commit()

        acknowledged = _incident_action(
            incident.id, "acknowledged", "Reviewing", self.admin_auth, self.db
        )
        self.assertEqual(acknowledged["status"], "acknowledged")
        resolved = _incident_action(incident.id, "resolved", "Addressed", self.admin_auth, self.db)
        self.assertEqual(resolved["status"], "resolved")
        self.assertIsNotNone(resolved["resolved_at"])
        self.assertEqual(self.db.scalar(select(func.count()).select_from(AlertEvent)), 2)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(AuditLog)), 2)
        with self.assertRaises(HTTPException) as conflict:
            _incident_action(incident.id, "acknowledged", None, self.admin_auth, self.db)
        self.assertEqual(conflict.exception.status_code, 409)

    def test_cleaning_task_transitions_keep_event_history_and_do_not_claim_verification(self):
        created = create_task(
            CreateTaskRequest(
                washroom_id=self.room.id, title="Clean and inspect", assignee_id=self.staff.id
            ),
            self.admin_auth,
            self.db,
        )
        self.assertEqual(created["status"], "assigned")
        self.assertEqual(created["assignee_id"], self.staff.id)
        started = _task_mutation(created["id"], self.staff_auth, self.db, transition="start")
        completed = _task_mutation(
            created["id"], self.staff_auth, self.db, transition="complete", note="Completed"
        )
        self.assertEqual(started["status"], "in_progress")
        self.assertEqual(completed["status"], "completed")
        self.assertEqual(
            [event["event_type"] for event in completed["events"]],
            ["assigned", "started", "completed"],
        )
        self.assertFalse(
            any("verified" in (event["note"] or "").lower() for event in completed["events"])
        )
        self.assertEqual(self.db.scalar(select(func.count()).select_from(CleaningEvent)), 3)

    def test_task_and_incident_ids_are_hidden_outside_organization(self):
        other_org = Organization(id=uuid4(), name="Other", status="active")
        other_facility = Facility(
            id=uuid4(), organization_id=other_org.id, name="Other", timezone="UTC", status="active"
        )
        other_room = Washroom(
            id=uuid4(),
            facility_id=other_facility.id,
            name="Other washroom",
            status="active",
            capability_state="unverified",
        )
        other_user = User(
            id=uuid4(),
            organization_id=other_org.id,
            email_normalized="other@example.com",
            display_name="Other",
            role="facility_admin",
            status="active",
        )
        self.db.add_all([other_org, other_facility, other_room, other_user])
        self.db.flush()
        foreign_task = create_task(
            CreateTaskRequest(washroom_id=other_room.id, title="Private task"),
            AuthContext(
                other_user,
                UserSession(
                    id=uuid4(),
                    user_id=other_user.id,
                    token_hash="e",
                    csrf_token_hash="f",
                    expires_at=datetime.now(UTC),
                ),
            ),
            self.db,
        )
        self.db.commit()
        with self.assertRaises(HTTPException) as hidden:
            get_task(foreign_task["id"], self.admin_auth, self.db)
        self.assertEqual(hidden.exception.status_code, 404)

    def test_independent_confirmation_and_eri_require_valid_physical_recovery(self):
        created = create_task(
            CreateTaskRequest(
                washroom_id=self.room.id, title="Clean and inspect", assignee_id=self.staff.id
            ),
            self.admin_auth,
            self.db,
        )
        _task_mutation(created["id"], self.staff_auth, self.db, transition="start")
        _task_mutation(created["id"], self.staff_auth, self.db, transition="complete")
        confirmation = confirm_cleaning(
            created["id"],
            CleaningConfirmationRequest(outcome="confirmed", note="Inspection passed"),
            self.admin_auth,
            self.db,
        )
        self.assertEqual(confirmation["outcome"], "confirmed")
        confirmed_at = confirmation["confirmed_at"]
        no_sensor_recovery = cleaning_recovery(self.room.id, 100, self.admin_auth, self.db)
        self.assertEqual(no_sensor_recovery["eri"]["with_observed_recovery"], 0)
        self.assertIsNone(no_sensor_recovery["items"][0]["recovery_seconds"])
        self.assertEqual(
            no_sensor_recovery["items"][0]["sensor_response_trend"]["status"], "unknown"
        )
        self.db.add_all(
            [
                HygieneScore(
                    id=uuid4(),
                    washroom_id=self.room.id,
                    value=90,
                    classification="clean",
                    algorithm_version="fusion-test",
                    quality="valid",
                    source_mode="live_hardware",
                    calculated_at=confirmed_at + timedelta(minutes=6),
                    explanation=[],
                ),
                HygieneScore(
                    id=uuid4(),
                    washroom_id=self.room.id,
                    value=99,
                    classification="clean",
                    algorithm_version="fusion-test",
                    quality="valid",
                    source_mode="simulation",
                    calculated_at=confirmed_at + timedelta(minutes=1),
                    explanation=[],
                ),
                HygieneScore(
                    id=uuid4(),
                    washroom_id=self.room.id,
                    value=99,
                    classification="clean",
                    algorithm_version="fusion-test",
                    quality="uncalibrated",
                    source_mode="live_hardware",
                    calculated_at=confirmed_at + timedelta(minutes=2),
                    explanation=[],
                ),
            ]
        )
        self.db.commit()
        report = cleaning_recovery(self.room.id, 100, self.admin_auth, self.db)
        self.assertEqual(report["eri"]["confirmed_cleanings"], 1)
        self.assertEqual(report["eri"]["with_observed_recovery"], 1)
        self.assertEqual(report["eri"]["recovery_coverage_percent"], 100.0)
        self.assertEqual(report["items"][0]["recovery_seconds"], 360)

    def test_task_completer_cannot_self_confirm_and_open_task_cannot_be_confirmed(self):
        created = create_task(
            CreateTaskRequest(washroom_id=self.room.id, title="Clean"), self.admin_auth, self.db
        )
        with self.assertRaises(HTTPException) as not_completed:
            confirm_cleaning(
                created["id"],
                CleaningConfirmationRequest(outcome="confirmed", note="Checked"),
                self.admin_auth,
                self.db,
            )
        self.assertEqual(not_completed.exception.status_code, 409)
        started = _task_mutation(created["id"], self.admin_auth, self.db, transition="start")
        _task_mutation(started["id"], self.admin_auth, self.db, transition="complete")
        with self.assertRaises(HTTPException) as self_confirmation:
            confirm_cleaning(
                created["id"],
                CleaningConfirmationRequest(outcome="confirmed", note="Self check"),
                self.admin_auth,
                self.db,
            )
        self.assertEqual(self_confirmation.exception.status_code, 403)

    def test_recovery_response_reports_only_calibrated_live_mq135_trend(self):
        created = create_task(
            CreateTaskRequest(washroom_id=self.room.id, title="Clean", assignee_id=self.staff.id),
            self.admin_auth,
            self.db,
        )
        _task_mutation(created["id"], self.staff_auth, self.db, transition="start")
        _task_mutation(created["id"], self.staff_auth, self.db, transition="complete")
        confirmation = confirm_cleaning(
            created["id"],
            CleaningConfirmationRequest(outcome="confirmed", note="Independent inspection"),
            self.admin_auth,
            self.db,
        )
        confirmed_at = confirmation["confirmed_at"]
        device = Device(
            id=uuid4(),
            washroom_id=self.room.id,
            name="ESP32",
            device_key_hash="a" * 64,
            status="online",
        )
        sensor = Sensor(
            id=uuid4(),
            device_id=device.id,
            sensor_key="mq135",
            model="MQ-135",
            sensor_type="gas",
            status="online",
            calibration_metadata={
                "calibration_version": "site-v1",
                "approval": {
                    "status": "approved",
                    "approved_by": "reviewer",
                    "approved_at": "2026-12-21T10:00:00Z",
                },
            },
        )
        records = []
        points = [(80, -30), (82, -20), (78, -10), (50, 10), (48, 20), (52, 30)]
        for sequence, (value, offset) in enumerate(points, 1):
            observed_at = confirmed_at + timedelta(seconds=offset)
            event = TelemetryEvent(
                id=uuid4(),
                device_id=device.id,
                sequence=sequence,
                observed_at=observed_at,
                firmware_version="test",
                source_mode="live_hardware",
                payload_hash=str(sequence) * 64,
                validation_result="accepted",
            )
            reading = SensorReading(
                id=uuid4(),
                telemetry_event_id=event.id,
                sensor_id=sensor.id,
                sensor_key="mq135",
                metric="relative_index",
                raw_value=value,
                normalized_value=None,
                unit="1",
                quality="valid",
                observed_at=observed_at,
                metadata_json={},
            )
            records.extend((event, reading))
        self.db.add_all([device, sensor, *records])
        self.db.commit()

        report = cleaning_recovery(self.room.id, 100, self.admin_auth, self.db)
        trend = report["items"][0]["sensor_response_trend"]
        self.assertEqual(trend["status"], "decreasing")
        self.assertEqual(trend["pre_sample_count"], 3)
        self.assertEqual(trend["post_sample_count"], 3)
        self.assertIn("not proof of cleaning", trend["interpretation"])

    def test_rework_finding_reopens_task_and_keeps_inspection_audited(self):
        created = create_task(
            CreateTaskRequest(washroom_id=self.room.id, title="Clean", assignee_id=self.staff.id),
            self.admin_auth,
            self.db,
        )
        _task_mutation(created["id"], self.staff_auth, self.db, transition="start")
        _task_mutation(created["id"], self.staff_auth, self.db, transition="complete")
        result = confirm_cleaning(
            created["id"],
            CleaningConfirmationRequest(outcome="rework_required", note="Floor still wet"),
            self.admin_auth,
            self.db,
        )
        self.assertEqual(result["outcome"], "rework_required")
        task = self.db.get(CleaningTask, created["id"])
        self.assertEqual(task.status, "in_progress")
        self.assertIsNone(task.completed_at)
        self.assertEqual(
            self.db.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "cleaning_task.reopened_for_rework")
            ),
            1,
        )


if __name__ == "__main__":
    unittest.main()
