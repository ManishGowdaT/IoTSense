import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

from gateway import run
from gateway.outbox import OutboxError, TelemetryOutbox


def source_event(sequence: int, *, raw: int = 321, boot: str = "AA01") -> dict:
    return {
        "type": "telemetry",
        "schema_version": 1,
        "device_id": "ESP32-WASH-001",
        "boot_id": boot,
        "sequence": sequence,
        "uptime_ms": sequence * 2000,
        "mq135_raw": raw,
        "mq3_raw": raw + 1,
        "mq135_relative_index": raw / 4095 * 100,
        "mq3_relative_index": (raw + 1) / 4095 * 100,
        "mq135_pin_voltage_v": raw / 4095 * 3.3,
        "mq3_pin_voltage_v": (raw + 1) / 4095 * 3.3,
        "bme680_simulated": False,
        "bme680_valid": False,
        "bme680_gas_valid": False,
        "bme680_heater_stable": False,
    }


class DeterministicStop:
    """Event-compatible test stop that records waits without using wall time."""

    def __init__(self, *, stop_after_waits: int | None = None):
        self.stopped = False
        self.stop_after_waits = stop_after_waits
        self.waits: list[float] = []

    def is_set(self) -> bool:
        return self.stopped

    def set(self) -> None:
        self.stopped = True

    def wait(self, seconds: float) -> bool:
        self.waits.append(seconds)
        if (
            self.stop_after_waits is not None
            and len(self.waits) >= self.stop_after_waits
        ):
            self.stopped = True
        return self.stopped


class FaultMatrixTests(unittest.TestCase):
    def test_api_outage_device_reboot_ordered_replay_and_recovery(self):
        with tempfile.TemporaryDirectory() as temporary:
            outbox = TelemetryOutbox(Path(temporary) / "matrix.sqlite3")
            outbox.initialize_sequence(70)
            queued_sequence, inserted = outbox.enqueue(
                source_event(0), firmware_version="0.2.0"
            )
            self.assertEqual((queued_sequence, inserted), (70, True))

            outage_stop = DeterministicStop(stop_after_waits=2)
            with patch.object(
                run, "_request_json", side_effect=URLError("injected API outage")
            ) as request:
                run._sender("http://127.0.0.1:8000", "x" * 48, outbox, outage_stop, [])
            self.assertEqual(request.call_count, 2)
            self.assertEqual(outage_stop.waits, [1.0, 2.0])
            pending_during_outage = outbox.pending()
            self.assertEqual([item["sequence"] for item in pending_during_outage], [70])
            self.assertEqual(pending_during_outage[0]["attempts"], 2)

            # Device reboot resets its local sequence, but the durable gateway
            # sequence continues and queued records retain their send order.
            rebooted_sequence, rebooted_inserted = outbox.enqueue(
                source_event(0, raw=322, boot="BB02"), firmware_version="0.2.0"
            )
            self.assertEqual((rebooted_sequence, rebooted_inserted), (71, True))
            duplicate = outbox.enqueue(source_event(0), firmware_version="0.2.0")
            self.assertEqual(duplicate, (70, False))
            with self.assertRaises(OutboxError):
                outbox.enqueue(source_event(0, raw=999), firmware_version="0.2.0")

            delivered: list[int] = []
            recovery_stop = DeterministicStop()

            def recovered_api(_url, _key, *, payload):
                delivered.append(payload["sequence"])
                if len(delivered) == 2:
                    recovery_stop.set()
                return {"sequence": payload["sequence"]}

            with patch.object(run, "_request_json", side_effect=recovered_api):
                run._sender(
                    "http://127.0.0.1:8000", "x" * 48, outbox, recovery_stop, []
                )

            self.assertEqual(delivered, [70, 71])
            self.assertEqual(outbox.pending(), [])
            self.assertEqual(
                outbox.enqueue(
                    source_event(0, raw=322, boot="BB02"), firmware_version="0.2.0"
                ),
                (71, False),
            )


if __name__ == "__main__":
    unittest.main()
