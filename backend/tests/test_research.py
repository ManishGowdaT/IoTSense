import csv
import hashlib
import io
import json
import unittest
import zipfile
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.api.auth import AuthContext, _digest, require_csrf
from app.api.auth import settings as auth_settings
from app.api.research import (
    ResearchInspectionRequest,
    create_inspection,
    export_research_bundle,
    list_inspections,
    router,
)
from app.db.base import Base
from app.models import (
    AuditLog,
    Device,
    Facility,
    Organization,
    ResearchInspection,
    SensorReading,
    TelemetryEvent,
    User,
    UserSession,
    Washroom,
)


class ResearchWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.now = datetime.now(UTC).replace(microsecond=0)
        self.org = Organization(id=uuid4(), name="Org", status="active")
        self.facility = Facility(
            id=uuid4(),
            organization_id=self.org.id,
            name="Facility",
            timezone="UTC",
            status="active",
        )
        self.room = Washroom(
            id=uuid4(), facility_id=self.facility.id, name="Washroom 1", status="active"
        )
        self.admin = self.user("admin@example.com", "facility_admin")
        self.viewer = self.user("viewer@example.com", "viewer")
        self.admin_auth = self.auth(self.admin)
        self.viewer_auth = self.auth(self.viewer)
        self.db.add_all([self.org, self.facility, self.room, self.admin, self.viewer])
        self.db.commit()

    def user(self, email: str, role: str) -> User:
        return User(
            id=uuid4(),
            organization_id=self.org.id,
            email_normalized=email,
            display_name=role,
            role=role,
            status="active",
        )

    def auth(self, user: User) -> AuthContext:
        return AuthContext(
            user,
            UserSession(
                id=uuid4(),
                user_id=user.id,
                token_hash=uuid4().hex,
                csrf_token_hash=uuid4().hex,
                expires_at=self.now + timedelta(hours=1),
            ),
        )

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_inspection_is_protocol_linked_scoped_and_audited(self):
        request = ResearchInspectionRequest(
            washroom_id=self.room.id,
            inspected_at=self.now.isoformat(),
            protocol_version="washroom-check-v2",
            condition_label="moderate",
            blinding_status="unknown",
            note="Human observation only",
        )
        result = create_inspection(request, self.admin_auth, self.db)
        self.assertEqual(result["condition_label"], "moderate")
        self.assertEqual(result["protocol_version"], "washroom-check-v2")
        self.assertEqual(
            self.db.query(AuditLog).filter_by(action="research.inspection.create").count(), 1
        )
        page = list_inspections(None, None, None, self.room.id, 1, 10, self.viewer_auth, self.db)
        self.assertEqual(page["total"], 1)
        self.assertEqual(page["items"][0]["id"], result["id"])
        self.assertNotIn("note", page["items"][0])
        self.assertNotIn("evidence_reference", page["items"][0])

    def test_maintenance_user_cannot_create_and_other_tenant_is_hidden(self):
        staff = self.user("staff@example.com", "maintenance_staff")
        self.db.add(staff)
        self.db.commit()
        with self.assertRaises(HTTPException) as denied:
            create_inspection(
                ResearchInspectionRequest(
                    washroom_id=self.room.id,
                    inspected_at=self.now,
                    protocol_version="v1",
                    condition_label="clean",
                    blinding_status="blinded",
                ),
                self.auth(staff),
                self.db,
            )
        self.assertEqual(denied.exception.status_code, 403)
        self.assertEqual(
            list_inspections(None, None, None, uuid4(), 1, 10, self.viewer_auth, self.db)["total"],
            0,
        )

    def test_inspection_post_requires_valid_csrf_cookie_and_header(self):
        token = "phase9-csrf-token"
        self.admin_auth.session.csrf_token_hash = _digest(token)
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/research/inspections",
            "headers": [(b"cookie", f"{auth_settings.csrf_cookie_name}={token}".encode())],
        }
        request = Request(scope)
        route = next(
            route
            for route in router.routes
            if getattr(route, "path", "") == "/api/v1/research/inspections"
        )
        self.assertIs(route.dependant.dependencies[0].call, require_csrf)
        with self.assertRaises(HTTPException) as rejected:
            require_csrf(request, self.admin_auth, None)
        self.assertEqual(rejected.exception.status_code, 403)
        self.assertIs(require_csrf(request, self.admin_auth, token), self.admin_auth)

    def test_export_is_reproducible_scoped_and_excludes_free_text_and_simulation_by_default(self):
        device = Device(
            id=uuid4(),
            washroom_id=self.room.id,
            name="Device",
            device_key_hash="a" * 64,
            status="online",
        )
        self.db.add(device)
        self.db.flush()
        for sequence, source in ((1, "live_hardware"), (2, "simulation")):
            event = TelemetryEvent(
                id=uuid4(),
                device_id=device.id,
                sequence=sequence,
                observed_at=self.now - timedelta(minutes=2),
                firmware_version="0.2",
                source_mode=source,
                payload_hash=str(sequence) * 64,
                validation_result="accepted",
            )
            self.db.add(event)
            self.db.flush()
            self.db.add(
                SensorReading(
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
            )
        self.db.add(
            ResearchInspection(
                id=uuid4(),
                washroom_id=self.room.id,
                inspector_user_id=self.admin.id,
                inspected_at=self.now,
                protocol_version="v1",
                condition_label="clean",
                blinding_status="blinded",
                note="PRIVATE NOTE",
                evidence_reference="private-ref",
            )
        )
        self.db.commit()
        first = export_research_bundle(
            self.now - timedelta(hours=1),
            self.now + timedelta(seconds=1),
            None,
            self.room.id,
            False,
            self.admin_auth,
            self.db,
        )
        second = export_research_bundle(
            self.now - timedelta(hours=1),
            self.now + timedelta(seconds=1),
            None,
            self.room.id,
            False,
            self.admin_auth,
            self.db,
        )
        self.assertEqual(first.body, second.body)
        with zipfile.ZipFile(io.BytesIO(first.body)) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            csv_data = archive.read("data.csv")
        self.assertEqual(manifest["csv_sha256"], hashlib.sha256(csv_data).hexdigest())
        self.assertEqual(manifest["record_count"], 2)
        self.assertEqual(manifest["source_modes"], ["live_hardware"])
        body = csv_data.decode("utf-8")
        self.assertIn("research_inspection", body)
        self.assertNotIn("simulation", body)
        self.assertNotIn("PRIVATE NOTE", body)
        self.assertNotIn("private-ref", body)
        rows = list(csv.DictReader(io.StringIO(body)))
        self.assertEqual({row["washroom_id"] for row in rows}, {str(self.room.id)})
        self.assertNotIn("inspector_user_id", manifest["included_fields"])


if __name__ == "__main__":
    unittest.main()
