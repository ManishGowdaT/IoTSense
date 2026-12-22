import unittest
from datetime import UTC, datetime

from gateway.telemetry import TelemetryMappingError, map_firmware_record


class FirmwareMappingTests(unittest.TestCase):
    def setUp(self):
        self.record = {
            "type": "telemetry", "schema_version": 1, "device_id": "ESP32-WASH-001",
            "boot_id": "A1B2C3D4", "sequence": 5, "uptime_ms": 10000,
            "mq135_raw": 507, "mq3_raw": 738,
            "mq135_relative_index": 12.38, "mq3_relative_index": 18.02,
            "mq135_pin_voltage_v": 0.409, "mq3_pin_voltage_v": 0.595,
            "bme680_simulated": False, "bme680_valid": True,
            "bme680_gas_valid": True, "bme680_heater_stable": True,
            "temperature_c": 26.2, "humidity_pct": 56.3,
            "pressure_hpa": 1014.4, "gas_resistance_kohm": 87.08,
        }
        self.timestamp = datetime(2026, 11, 1, 10, 0, tzinfo=UTC)

    def mapped(self):
        return map_firmware_record(self.record, gateway_sequence=12, firmware_version="0.2.0", observed_at=self.timestamp)

    def test_board_version_and_channel_quality(self):
        self.record.update(firmware_version="board-build", pressure_pa=100001,
                           quality={"gas_resistance": "warming_up", "mq3": "invalid"})
        payload = self.mapped()
        self.assertEqual(payload["firmware_version"], "board-build")
        rows = {(o["sensor_key"], o["metric"]): o for o in payload["observations"]}
        self.assertEqual(rows["bme680", "pressure_pa"]["value"], 100001)
        self.assertIsNone(rows["bme680", "gas_resistance_ohm"]["value"])
        self.assertEqual(rows["bme680", "gas_resistance_ohm"]["quality"], "warming_up")
        self.assertEqual(rows["mq3", "analog_raw"]["value"], 738)
        self.assertEqual(rows["mq3", "analog_raw"]["quality"], "invalid")

    def test_missing_mq_channel_preserves_other_channels(self):
        self.record.update(mq3_quality="missing", mq3_raw=None)
        del self.record["mq3_pin_voltage_v"], self.record["mq3_relative_index"]
        rows = {(o["sensor_key"], o["metric"]): o for o in self.mapped()["observations"]}
        self.assertIsNone(rows["mq3", "analog_raw"]["value"])
        self.assertEqual(rows["mq3", "relative_index"]["quality"], "missing")
        self.assertEqual(rows["mq135", "analog_raw"]["value"], 507)
        self.assertEqual(rows["bme680", "temperature_c"]["value"], 26.2)

    def test_disabled_bme_keeps_mq_readings_and_marks_environment_missing(self):
        self.record.update(bme680_enabled=False, bme680_environment_valid=False,
                           bme680_valid=False, bme680_gas_valid=False,
                           bme680_heater_stable=False, bme680_heater_enabled=False)
        rows = self.mapped()["observations"]
        self.assertEqual(next(r["value"] for r in rows if r["sensor_key"] == "mq135"), 507)
        for row in rows:
            if row["sensor_key"] == "bme680":
                self.assertIsNone(row["value"])
                self.assertEqual(row["quality"], "missing")
                self.assertFalse(row["metadata"]["bme680_enabled"])
        self.record["bme680_environment_valid"] = True
        with self.assertRaises(TelemetryMappingError):
            self.mapped()

    def test_preserves_raw_adc_and_maps_units(self):
        payload = self.mapped()
        self.assertEqual(payload["sequence"], 12)
        by_metric = {(o["sensor_key"], o["metric"]): o for o in payload["observations"]}
        self.assertEqual(by_metric[("mq135", "analog_raw")]["value"], 507)
        self.assertEqual(by_metric[("mq3", "analog_raw")]["value"], 738)
        self.assertEqual(by_metric[("bme680", "pressure_pa")]["value"], 101440)
        self.assertEqual(by_metric[("bme680", "gas_resistance_ohm")]["value"], 87080)
        self.assertEqual(by_metric[("mq135", "analog_raw")]["quality"], "uncalibrated")

    def test_keeps_boot_provenance(self):
        payload = self.mapped()
        self.assertEqual(payload["observations"][0]["metadata"]["boot_id"], "A1B2C3D4")
        self.assertEqual(payload["observations"][0]["metadata"]["device_sequence"], 5)

    def test_missing_bme_is_explicit_and_does_not_drop_mq(self):
        self.record.update(bme680_valid=False, bme680_gas_valid=False, bme680_heater_stable=False)
        payload = self.mapped()
        by_metric = {(o["sensor_key"], o["metric"]): o for o in payload["observations"]}
        self.assertEqual(by_metric[("mq3", "analog_raw")]["value"], 738)
        self.assertIsNone(by_metric[("bme680", "temperature_c")]["value"])
        self.assertEqual(by_metric[("bme680", "temperature_c")]["quality"], "missing")

    def test_current_boot_and_environment_survive_missing_gas(self):
        self.record.update(
            boot_id="513240c6f80808217fb876ad6081bada",
            bme680_valid=False, bme680_environment_valid=True,
            bme680_gas_valid=False, bme680_heater_stable=False,
            gas_resistance_kohm=None,
            mq3_adc_mv=610, mq3_average_raw=737.5, mq3_average_mv=609.5,
        )
        observations = self.mapped()["observations"]
        by_metric = {(o["sensor_key"], o["metric"]): o for o in observations}
        self.assertEqual(by_metric[("bme680", "temperature_c")]["value"], 26.2)
        self.assertEqual(by_metric[("bme680", "pressure_pa")]["value"], 101440)
        self.assertIsNone(by_metric[("bme680", "gas_resistance_ohm")]["value"])
        raw = by_metric[("mq3", "analog_raw")]
        self.assertEqual(raw["value"], 738)
        self.assertEqual(raw["metadata"]["average_raw"], 737.5)
        self.assertEqual(raw["metadata"]["adc_mv"], 610)

    def test_disabled_heater_excludes_gas_and_preserves_recovery_provenance(self):
        self.record.update(bme680_environment_valid=True, bme680_heater_enabled=False,
                           bme680_heater_temperature_c=0, bme680_heater_duration_ms=0,
                           bme680_recovery_reason="heated_conversion_failed")
        observations = self.mapped()["observations"]
        gas = next(o for o in observations if o["metric"] == "gas_resistance_ohm")
        self.assertIsNone(gas["value"])
        self.assertEqual(gas["metadata"]["bme680_recovery_reason"], "heated_conversion_failed")
        self.assertEqual(observations[0]["metadata"]["bme680_heater_temperature_c"], 0)

    def test_rejects_boot_ids_beyond_current_firmware_length(self):
        self.record["boot_id"] = "a" * 33
        with self.assertRaises(TelemetryMappingError):
            self.mapped()

    def test_rejects_simulated_or_wrong_device_records(self):
        self.record["bme680_simulated"] = True
        with self.assertRaises(TelemetryMappingError):
            self.mapped()
        self.record["bme680_simulated"] = False
        self.record["device_id"] = "other"
        with self.assertRaises(TelemetryMappingError):
            self.mapped()

    def test_rejects_invalid_adc_or_bme_quality(self):
        self.record["mq3_raw"] = 4096
        with self.assertRaises(TelemetryMappingError):
            self.mapped()
        self.record["mq3_raw"] = 738
        self.record["bme680_gas_valid"] = False
        payload = self.mapped()
        gas = next(o for o in payload["observations"] if o["metric"] == "gas_resistance_ohm")
        self.assertIsNone(gas["value"])
        self.assertEqual(gas["quality"], "missing")


if __name__ == "__main__":
    unittest.main()
