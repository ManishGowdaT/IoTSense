import tempfile
import unittest
from pathlib import Path

from gateway.outbox import OutboxError, TelemetryOutbox


def event(sequence=0, raw=321, boot="AA01"):
    return {
        "type": "telemetry", "schema_version": 1, "device_id": "ESP32-WASH-001",
        "boot_id": boot, "sequence": sequence, "uptime_ms": sequence * 2000,
        "mq135_raw": raw, "mq3_raw": raw + 1,
        "mq135_relative_index": raw / 4095 * 100, "mq3_relative_index": (raw + 1) / 4095 * 100,
        "mq135_pin_voltage_v": raw / 4095 * 3.3, "mq3_pin_voltage_v": (raw + 1) / 4095 * 3.3,
        "bme680_simulated": False, "bme680_valid": False,
        "bme680_gas_valid": False, "bme680_heater_stable": False,
    }


class OutboxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "queue.sqlite3"
        self.box = TelemetryOutbox(self.path)
        self.box.initialize_sequence(0)

    def tearDown(self):
        self.temp.cleanup()

    def test_monotonic_backend_sequence_survives_restart_and_device_reboot(self):
        self.assertEqual(self.box.enqueue(event(0), firmware_version="0.2"), (0, True))
        self.assertEqual(self.box.enqueue(event(1), firmware_version="0.2"), (1, True))
        self.box = TelemetryOutbox(self.path)
        self.assertEqual(self.box.enqueue(event(0, boot="BB02"), firmware_version="0.2"), (2, True))

    def test_exact_replay_is_not_queued_twice_and_changed_replay_conflicts(self):
        self.box.enqueue(event(0), firmware_version="0.2")
        self.assertEqual(self.box.enqueue(event(0), firmware_version="0.2"), (0, False))
        with self.assertRaises(OutboxError):
            self.box.enqueue(event(0, raw=400), firmware_version="0.2")

    def test_pending_is_ordered_attempts_and_acknowledgement_are_durable(self):
        self.box.enqueue(event(1), firmware_version="0.2")
        self.box.enqueue(event(2), firmware_version="0.2")
        self.box.mark_attempt(0)
        pending = self.box.pending()
        self.assertEqual([item["sequence"] for item in pending], [0, 1])
        self.assertEqual(pending[0]["attempts"], 1)
        self.box.acknowledge(0)
        self.assertEqual([item["sequence"] for item in self.box.pending()], [1])
        self.box.acknowledge(1)
        self.assertEqual(self.box.enqueue(event(1), firmware_version="0.2"), (0, False))

    def test_unacknowledged_delivery_survives_gateway_restart(self):
        self.box.enqueue(event(7), firmware_version="0.2")
        self.box.mark_attempt(0)
        restarted = TelemetryOutbox(self.path)
        pending = restarted.pending()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["sequence"], 0)
        self.assertEqual(pending[0]["attempts"], 1)
        restarted.acknowledge(0)
        self.assertEqual(restarted.pending(), [])

    def test_api_sequence_baseline_is_used_only_for_an_uninitialized_spool(self):
        box = TelemetryOutbox(Path(self.temp.name) / "fresh.sqlite3")
        box.initialize_sequence(50)
        self.assertEqual(box.enqueue(event(0), firmware_version="0.2"), (50, True))
        box.initialize_sequence(500)
        self.assertEqual(box.enqueue(event(1), firmware_version="0.2"), (51, True))

    def test_full_queue_refuses_new_data_without_dropping_pending(self):
        box = TelemetryOutbox(self.path, max_pending=1)
        box.initialize_sequence(0)
        box.enqueue(event(0), firmware_version="0.2")
        with self.assertRaises(OutboxError):
            box.enqueue(event(1), firmware_version="0.2")
        self.assertEqual(len(box.pending()), 1)


if __name__ == "__main__":
    unittest.main()
