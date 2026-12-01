import hashlib
import unittest
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import HTTPException, Response
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.auth import AuthContext, list_users, require_roles
from app.api.devices import (
    ProvisionDeviceRequest,
    get_device,
    list_devices,
    provision_device,
    revoke_device,
    rotate_device_key,
)
from app.db.base import Base
from app.models import Device, Facility, Organization, User, UserSession, Washroom


class IdentityAndProvisioningTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.org_a = Organization(id=uuid4(), name="Org A", status="active")
        self.org_b = Organization(id=uuid4(), name="Org B", status="active")
        facility_a = Facility(id=uuid4(), organization_id=self.org_a.id, name="Facility A")
        facility_b = Facility(id=uuid4(), organization_id=self.org_b.id, name="Facility B")
        self.room_a = Washroom(id=uuid4(), facility_id=facility_a.id, name="Room A")
        self.room_b = Washroom(id=uuid4(), facility_id=facility_b.id, name="Room B")
        self.admin_a = self._user(self.org_a, "admin-a@example.com", "facility_admin")
        self.admin_b = self._user(self.org_b, "admin-b@example.com", "facility_admin")
        self.viewer_a = self._user(self.org_a, "viewer-a@example.com", "viewer")
        self.device_a = Device(
            id=uuid4(), washroom_id=self.room_a.id, name="Device A",
            device_key_hash=hashlib.sha256(b"existing-secret").hexdigest(), status="unknown",
        )
        self.device_b = Device(
            id=uuid4(), washroom_id=self.room_b.id, name="Device B",
            device_key_hash=hashlib.sha256(b"other-secret").hexdigest(), status="unknown",
        )
        self.db.add_all([
            self.org_a, self.org_b, facility_a, facility_b, self.room_a, self.room_b,
            self.admin_a, self.admin_b, self.viewer_a, self.device_a, self.device_b,
        ])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    @staticmethod
    def _user(org, email, role):
        return User(
            id=uuid4(), organization_id=org.id, email_normalized=email,
            display_name=email.split("@")[0], role=role, status="active",
        )

    @staticmethod
    def _auth(user):
        return AuthContext(
            user,
            UserSession(
                id=uuid4(), user_id=user.id, token_hash="session-hash",
                csrf_token_hash="csrf-hash", expires_at=datetime.now(UTC),
            ),
        )

    def test_facility_admin_device_list_is_tenant_scoped(self):
        page = list_devices(page=1, page_size=50, auth=self._auth(self.admin_a), db=self.db)
        self.assertEqual([item.id for item in page.items], [self.device_a.id])
        self.assertEqual(page.total, 1)

    def test_cross_tenant_device_lookup_is_not_disclosed(self):
        with self.assertRaises(HTTPException) as raised:
            get_device(self.device_b.id, auth=self._auth(self.admin_a), db=self.db)
        self.assertEqual(raised.exception.status_code, 404)

    def test_provisioning_returns_one_time_key_and_persists_only_hash(self):
        result = provision_device(
            ProvisionDeviceRequest(
                name="New device", washroom_id=self.room_a.id,
                expected_sensor_keys=["bme680", "mq135", "mq3"],
            ),
            auth=self._auth(self.admin_a), db=self.db,
        )
        persisted = self.db.get(Device, result.device.id)
        self.assertIsNotNone(persisted)
        expected_hash = hashlib.sha256(result.device_key.encode()).hexdigest()
        self.assertEqual(persisted.device_key_hash, expected_hash)
        self.assertNotEqual(persisted.device_key_hash, result.device_key)
        self.assertEqual(result.device.sensor_keys, ["bme680", "mq135", "mq3"])

    def test_provisioning_rejects_other_tenant_and_non_admin(self):
        payload = ProvisionDeviceRequest(
            name="Denied", washroom_id=self.room_b.id, expected_sensor_keys=["mq135"],
        )
        with self.assertRaises(HTTPException) as cross_tenant:
            provision_device(payload, auth=self._auth(self.admin_a), db=self.db)
        self.assertEqual(cross_tenant.exception.status_code, 404)

        local_payload = ProvisionDeviceRequest(
            name="Denied", washroom_id=self.room_a.id, expected_sensor_keys=["mq135"],
        )
        with self.assertRaises(HTTPException) as non_admin:
            provision_device(local_payload, auth=self._auth(self.viewer_a), db=self.db)
        self.assertEqual(non_admin.exception.status_code, 403)

    def test_key_rotation_invalidates_old_secret_and_revoked_device_cannot_rotate(self):
        old_hash = self.device_a.device_key_hash
        rotated = rotate_device_key(self.device_a.id, auth=self._auth(self.admin_a), db=self.db)
        self.assertNotEqual(rotated.device_key, old_hash)
        self.assertEqual(
            self.db.get(Device, self.device_a.id).device_key_hash,
            hashlib.sha256(rotated.device_key.encode()).hexdigest(),
        )

        revoke_device(self.device_a.id, response=Response(),
                      auth=self._auth(self.admin_a), db=self.db)
        with self.assertRaises(HTTPException) as raised:
            rotate_device_key(self.device_a.id, auth=self._auth(self.admin_a), db=self.db)
        self.assertEqual(raised.exception.status_code, 409)

    def test_user_list_is_tenant_scoped_and_role_guard_rejects_viewer(self):
        page = list_users(page=1, page_size=50, auth=self._auth(self.admin_a), db=self.db)
        self.assertEqual({item.id for item in page.items}, {self.admin_a.id, self.viewer_a.id})
        self.assertEqual(page.total, 2)
        with self.assertRaises(HTTPException) as raised:
            require_roles("super_admin", "facility_admin")(self._auth(self.viewer_a))
        self.assertEqual(raised.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
