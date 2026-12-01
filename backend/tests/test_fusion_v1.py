import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.services.fusion_v1 import (
    CHANNELS,
    ChannelCalibration,
    FusionConfig,
    FusionObservation,
    evaluate_fusion,
)
from app.services.rules_v1 import ScoreBands


class PaperFusionV1Tests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(UTC)
        self.site_id = uuid4()
        self.sensor_ids = {
            "mq135.relative_index": uuid4(),
            "bme680.gas_resistance_ohm": uuid4(),
            "bme680.relative_humidity_pct": uuid4(),
            "bme680.temperature_c": uuid4(),
        }
        self.config = FusionConfig(
            site_id=self.site_id,
            site_calibration_version="site-test-v1",
            approved_by="test-reviewer",
            approved_at=self.now,
            channels={
                "mq135.relative_index": ChannelCalibration(
                    self.sensor_ids["mq135.relative_index"], 10, 50, "a" * 64
                ),
                # Gas resistance falls as the configured contamination response rises.
                "bme680.gas_resistance_ohm": ChannelCalibration(
                    self.sensor_ids["bme680.gas_resistance_ohm"],
                    100_000,
                    50_000,
                    "b" * 64,
                ),
                "bme680.relative_humidity_pct": ChannelCalibration(
                    self.sensor_ids["bme680.relative_humidity_pct"], 40, 80, "c" * 64
                ),
                "bme680.temperature_c": ChannelCalibration(
                    self.sensor_ids["bme680.temperature_c"], 20, 30, "d" * 64
                ),
            },
            score_bands=ScoreBands(80, 50, "bands-test-v1", "test-reviewer"),
            freshness_seconds=300,
            min_samples_per_channel=3,
        )
        self.observations = []
        values = {
            "mq135.relative_index": ("mq135", "relative_index", "1", 30.0, {}),
            "bme680.gas_resistance_ohm": (
                "bme680",
                "gas_resistance_ohm",
                "Ohm",
                75_000.0,
                {"gas_valid": True, "heater_stable": True},
            ),
            "bme680.relative_humidity_pct": (
                "bme680",
                "relative_humidity_pct",
                "%",
                60.0,
                {},
            ),
            "bme680.temperature_c": ("bme680", "temperature_c", "Cel", 25.0, {}),
        }
        for key, (sensor_key, metric, unit, value, metadata) in values.items():
            for _ in range(3):
                self.observations.append(
                    FusionObservation(
                        id=uuid4(),
                        sensor_id=self.sensor_ids[key],
                        sensor_key=sensor_key,
                        metric=metric,
                        value=value,
                        unit=unit,
                        quality="valid",
                        source_mode="live_hardware",
                        observed_at=self.now,
                        metadata=metadata,
                    )
                )

    def evaluate(self, observations=None, config=None, now=None):
        return evaluate_fusion(
            washroom_id=uuid4(),
            config=config or self.config,
            observations=self.observations if observations is None else observations,
            now=now or self.now,
        )

    def test_golden_vector_uses_fixed_weights_and_decreasing_gas_anchor(self):
        result = self.evaluate()
        self.assertEqual(result.score, 50)
        self.assertEqual(result.classification, "moderate")
        self.assertEqual(result.quality, "valid")
        self.assertTrue(result.algorithm_version.startswith("paper-fusion-v1:"))
        self.assertEqual(len(result.algorithm_version), 32)
        self.assertEqual(
            tuple(item.weight for item in result.channel_contributions),
            (0.4, 0.3, 0.2, 0.1),
        )
        self.assertTrue(all(item.normalized_risk == 50 for item in result.channel_contributions))
        self.assertEqual(sum(item.weighted_risk for item in result.channel_contributions), 50)
        self.assertEqual(len(result.input_observation_ids), 12)
        self.assertEqual(result.alert, None)

    def test_scores_are_deterministic_and_use_medians_not_means(self):
        one = self.evaluate()
        mutated = list(self.observations)
        first = mutated[0]
        mutated[0] = FusionObservation(**{**first.__dict__, "value": 100.0})
        two = self.evaluate(observations=list(reversed(mutated)))
        self.assertEqual(one.score, two.score)
        self.assertEqual(one.channel_contributions[0].median_value, 30)

    def test_missing_or_undercovered_channel_gates_the_entire_score(self):
        filtered = [
            item
            for item in self.observations
            if item.sensor_key != "bme680" or item.metric != "temperature_c"
        ]
        result = self.evaluate(observations=filtered)
        self.assertIsNone(result.score)
        self.assertEqual(result.classification, "unknown")
        self.assertEqual(result.quality, "missing")
        self.assertEqual(result.channel_contributions, ())

    def test_score_boundaries_follow_reviewed_bands(self):
        clean = []
        dirty = []
        values = {
            "mq135.relative_index": (10, 50),
            "bme680.gas_resistance_ohm": (100_000, 50_000),
            "bme680.relative_humidity_pct": (40, 80),
            "bme680.temperature_c": (20, 30),
        }
        for item in self.observations:
            key = f"{item.sensor_key}.{item.metric}"
            clean_value, concern_value = values[key]
            clean.append(FusionObservation(**{**item.__dict__, "value": clean_value}))
            dirty.append(FusionObservation(**{**item.__dict__, "value": concern_value}))
        clean_result = self.evaluate(observations=clean)
        dirty_result = self.evaluate(observations=dirty)
        self.assertEqual((clean_result.score, clean_result.classification), (100, "clean"))
        self.assertEqual((dirty_result.score, dirty_result.classification), (0, "dirty"))

    def test_simulated_values_never_fill_physical_channel_gaps(self):
        physical = [
            item
            for item in self.observations
            if item.sensor_key != "bme680" or item.metric != "temperature_c"
        ]
        example = self.observations[-1]
        physical.extend(
            FusionObservation(**{**example.__dict__, "id": uuid4(), "source_mode": "simulated"})
            for _ in range(3)
        )
        result = self.evaluate(observations=physical)
        self.assertIsNone(result.score)
        self.assertTrue(
            any("Simulated observations were excluded" in line for line in result.explanation)
        )

    def test_invalid_bme_gas_does_not_count_as_a_valid_fusion_channel(self):
        observations = [
            FusionObservation(
                **{**item.__dict__, "metadata": {"gas_valid": False, "heater_stable": False}}
            )
            if item.metric == "gas_resistance_ohm"
            else item
            for item in self.observations
        ]
        result = self.evaluate(observations=observations)
        self.assertIsNone(result.score)
        self.assertEqual(result.quality, "invalid")

    def test_warming_up_channel_quality_remains_explicit(self):
        observations = [
            FusionObservation(**{**item.__dict__, "quality": "warming_up"})
            if item.metric == "temperature_c"
            else item
            for item in self.observations
        ]
        result = self.evaluate(observations=observations)
        self.assertIsNone(result.score)
        self.assertEqual(result.quality, "warming_up")

    def test_stale_and_future_samples_are_excluded(self):
        stale = [
            FusionObservation(**{**item.__dict__, "observed_at": self.now - timedelta(minutes=10)})
            if item.metric == "relative_index"
            else item
            for item in self.observations
        ]
        result = self.evaluate(observations=stale)
        self.assertIsNone(result.score)
        self.assertEqual(result.quality, "stale")
        future = [
            FusionObservation(**{**item.__dict__, "observed_at": self.now + timedelta(seconds=1)})
            if item.metric == "relative_index"
            else item
            for item in self.observations
        ]
        self.assertIsNone(self.evaluate(observations=future).score)

    def test_wrong_sensor_identity_cannot_satisfy_channel_coverage(self):
        changed = [
            FusionObservation(**{**item.__dict__, "sensor_id": uuid4()})
            if item.metric == "relative_index"
            else item
            for item in self.observations
        ]
        self.assertIsNone(self.evaluate(observations=changed).score)

    def test_missing_score_bands_keep_numeric_score_disabled(self):
        result = self.evaluate(config=FusionConfig(**{**self.config.__dict__, "score_bands": None}))
        self.assertIsNone(result.score)
        self.assertEqual(result.classification, "unknown")
        self.assertEqual(result.quality, "uncalibrated")
        self.assertEqual(len(result.channel_contributions), len(CHANNELS))

    def test_missing_calibration_anchor_fails_closed(self):
        channels = dict(self.config.channels)
        del channels["bme680.temperature_c"]
        config = FusionConfig(**{**self.config.__dict__, "channels": channels})
        result = self.evaluate(config=config)
        self.assertIsNone(result.score)
        self.assertEqual(result.quality, "uncalibrated")


if __name__ == "__main__":
    unittest.main()
