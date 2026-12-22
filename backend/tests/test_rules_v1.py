import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from pydantic import ValidationError

from app.core.config import Settings
from app.services.rules_v1 import Observation, RuleConfig, ScoreBands, evaluate


class HygieneRuleV1Tests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(UTC)
        self.washroom_id = uuid4()
        self.approved = {
            "calibration_version": "mq135-campus-v1",
            "baseline_index": 10,
            "attention_index": 50,
            "approval": {
                "status": "approved",
                "approved_by": "review-board-reference",
                "approved_at": "2026-10-01T00:00:00Z",
            },
        }
        self.config = RuleConfig(score_bands=ScoreBands(80, 50, "campus-bands-v1", "review-board-reference"))

    def observation(self, value=30, *, metadata=None, quality="valid", at=None, sensor="mq135", metric="relative_index"):
        return Observation(
            id=uuid4(), sensor_key=sensor, metric=metric, value=value, unit="1", quality=quality,
            observed_at=at or self.now, calibration_metadata=self.approved if metadata is None else metadata,
        )

    def test_approved_calibration_produces_deterministic_versioned_score(self):
        reading = self.observation(value=30)
        first = evaluate(washroom_id=self.washroom_id, observations=[reading], now=self.now, config=self.config)
        second = evaluate(washroom_id=self.washroom_id, observations=[reading], now=self.now, config=self.config)
        self.assertEqual(first.score, 50)
        self.assertEqual(first.classification, "moderate")
        self.assertEqual(first.quality, "valid")
        self.assertEqual(first.algorithm_version, "hygiene-v1:campus-bands-v1")
        self.assertEqual(first, second)
        self.assertEqual(first.input_observation_ids, (reading.id,))

    def test_score_band_boundaries_are_explicit(self):
        cases = [(10, 100, "clean"), (18, 80, "clean"), (30, 50, "moderate"), (31, 48, "dirty")]
        for reading_value, expected_score, expected_class in cases:
            with self.subTest(reading_value=reading_value):
                result = evaluate(
                    washroom_id=self.washroom_id,
                    observations=[self.observation(reading_value)], now=self.now, config=self.config,
                )
                self.assertEqual(result.score, expected_score)
                self.assertEqual(result.classification, expected_class)

    def test_unapproved_missing_stale_invalid_and_similar_sensor_inputs_never_score(self):
        cases = [
            (self.observation(metadata={}), "uncalibrated"),
            (self.observation(quality="uncalibrated"), "uncalibrated"),
            (self.observation(at=self.now - timedelta(minutes=6)), "stale"),
            (self.observation(quality="invalid"), "invalid"),
            (self.observation(sensor="mq3"), "missing"),
        ]
        for reading, expected_quality in cases:
            with self.subTest(expected_quality=expected_quality, sensor=reading.sensor_key):
                result = evaluate(washroom_id=self.washroom_id, observations=[reading], now=self.now, config=self.config)
                self.assertIsNone(result.score)
                self.assertEqual(result.classification, "unknown")
                self.assertEqual(result.quality, expected_quality)
                self.assertEqual(result.input_observation_ids, ())

    def test_missing_score_bands_keep_numeric_classification_disabled(self):
        result = evaluate(
            washroom_id=self.washroom_id, observations=[self.observation()], now=self.now,
            config=RuleConfig(score_bands=None),
        )
        self.assertIsNone(result.score)
        self.assertEqual(result.classification, "unknown")
        self.assertEqual(result.quality, "uncalibrated")

    def test_boolean_measurement_is_invalid_and_cannot_score(self):
        result = evaluate(
            washroom_id=self.washroom_id,
            observations=[self.observation(value=True)],
            now=self.now,
            config=self.config,
        )
        self.assertIsNone(result.score)
        self.assertEqual(result.classification, "unknown")
        self.assertEqual(result.quality, "invalid")

    def test_score_bands_require_threshold_pair_version_and_approver(self):
        self.assertIsNone(Settings(_env_file=None).hygiene_score_clean_min)
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, hygiene_score_clean_min=80, hygiene_score_moderate_min=50)


if __name__ == "__main__":
    unittest.main()
