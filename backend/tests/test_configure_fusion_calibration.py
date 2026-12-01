import unittest
from datetime import UTC, datetime
from uuid import UUID, uuid4

from scripts.configure_fusion_calibration import validate_fusion_calibration


class FusionCalibrationConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.payload = {
            "site_id": str(uuid4()),
            "version": "approved-site-v1",
            "approval": {
                "status": "approved",
                "approved_by": "independent-reviewer",
                "approved_at": datetime.now(UTC).isoformat(),
            },
            "channels": [
                {
                    "sensor_id": str(uuid4()),
                    "sensor_key": "mq135",
                    "metric": "relative_index",
                    "unit": "1",
                    "clean_reference": 10,
                    "concern_reference": 50,
                    "dataset_sha256": "a" * 64,
                },
                {
                    "sensor_id": str(uuid4()),
                    "sensor_key": "bme680",
                    "metric": "gas_resistance_ohm",
                    "unit": "Ohm",
                    "clean_reference": 100_000,
                    "concern_reference": 50_000,
                    "dataset_sha256": "b" * 64,
                },
                {
                    "sensor_id": str(uuid4()),
                    "sensor_key": "bme680",
                    "metric": "relative_humidity_pct",
                    "unit": "%",
                    "clean_reference": 40,
                    "concern_reference": 80,
                    "dataset_sha256": "c" * 64,
                },
                {
                    "sensor_id": str(uuid4()),
                    "sensor_key": "bme680",
                    "metric": "temperature_c",
                    "unit": "Cel",
                    "clean_reference": 20,
                    "concern_reference": 30,
                    "dataset_sha256": "d" * 64,
                },
            ],
        }

    def test_valid_approved_four_channel_candidate_is_normalized(self):
        result = validate_fusion_calibration(self.payload)
        self.assertEqual(result["site_id"], UUID(self.payload["site_id"]))
        self.assertEqual(len(result["channels"]), 4)
        self.assertEqual(
            result["channels"]["bme680.gas_resistance_ohm"]["clean_reference"], 100_000
        )

    def test_missing_or_duplicate_channels_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "All four"):
            validate_fusion_calibration({**self.payload, "channels": self.payload["channels"][:-1]})
        duplicate = [*self.payload["channels"], self.payload["channels"][0]]
        with self.assertRaisesRegex(ValueError, "exactly once"):
            validate_fusion_calibration({**self.payload, "channels": duplicate})

    def test_wrong_unit_or_unsupported_anchor_is_rejected(self):
        wrong_unit = [dict(item) for item in self.payload["channels"]]
        wrong_unit[0]["unit"] = "ppm"
        with self.assertRaisesRegex(ValueError, "requires unit"):
            validate_fusion_calibration({**self.payload, "channels": wrong_unit})
        invalid_range = [dict(item) for item in self.payload["channels"]]
        invalid_range[1]["clean_reference"] = 0
        with self.assertRaisesRegex(ValueError, "supported range"):
            validate_fusion_calibration({**self.payload, "channels": invalid_range})

    def test_unapproved_or_timezone_naive_approval_is_rejected(self):
        approval = {**self.payload["approval"], "status": "pending_review"}
        with self.assertRaisesRegex(ValueError, "approved"):
            validate_fusion_calibration({**self.payload, "approval": approval})
        approval = {**self.payload["approval"], "approved_at": "2026-11-01T10:00:00"}
        with self.assertRaisesRegex(ValueError, "include a timezone"):
            validate_fusion_calibration({**self.payload, "approval": approval})

    def test_source_dataset_hash_is_required(self):
        channels = [dict(item) for item in self.payload["channels"]]
        channels[0]["dataset_sha256"] = "example"
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            validate_fusion_calibration({**self.payload, "channels": channels})


if __name__ == "__main__":
    unittest.main()
