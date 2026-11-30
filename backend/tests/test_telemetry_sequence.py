import asyncio
import hashlib
import unittest
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException

from app.api.telemetry import telemetry_sequence


class FakeSession:
    def __init__(self, device):
        self.device = device
        self.calls = 0

    def scalar(self, _statement):
        self.calls += 1
        return self.device if self.calls == 1 else 27


class TelemetrySequenceEndpointTests(unittest.TestCase):
    def setUp(self):
        self.key = "gateway-test-key-" + "x" * 40
        self.device = SimpleNamespace(
            id=uuid4(), device_key_hash=hashlib.sha256(self.key.encode()).hexdigest(), revoked_at=None
        )
        self.session = FakeSession(self.device)

    def test_authenticated_key_reads_its_own_sequence_baseline(self):
        result = asyncio.run(telemetry_sequence(x_device_key=self.key, db=self.session))
        self.assertEqual(result, {"device_id": str(self.device.id), "latest_sequence": 27})

    def test_missing_device_credential_is_rejected(self):
        with self.assertRaises(HTTPException) as error:
            asyncio.run(telemetry_sequence(x_device_key=None, db=self.session))
        self.assertEqual(getattr(error.exception, "status_code", None), 401)
        self.assertEqual(self.session.calls, 0)


if __name__ == "__main__":
    unittest.main()
