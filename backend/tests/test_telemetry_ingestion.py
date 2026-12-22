import hashlib
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from gateway.telemetry import map_firmware_record
from pydantic import ValidationError
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.api.telemetry import TelemetryObservation, TelemetryRequest, _accept_telemetry
from app.core.config import Settings
from app.db.base import Base
from app.models import (
    Device,
    Facility,
    FacilityEnvironmentObservation,
    HygieneScore,
    Incident,
    Notification,
    Organization,
    ScoreInput,
    Sensor,
    SensorReading,
    TelemetryEvent,
    User,
    Washroom,
)


class TelemetryIngestionPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)
        self.key = "local-gateway-test-key-" + "x" * 40
        organization = Organization(id=uuid4(), name="Test org", status="active")
        self.notification_recipient = User(
            id=uuid4(),
            organization_id=organization.id,
            email_normalized="admin@example.com",
            display_name="Facility Admin",
            role="facility_admin",
            status="active",
        )
        facility = Facility(
            id=uuid4(),
            organization_id=organization.id,
            name="Test facility",
            timezone="UTC",
            status="active",
        )
        self.facility_id = facility.id
        washroom = Washroom(
            id=uuid4(),
            facility_id=facility.id,
            name="Washroom 1",
            status="active",
            capability_state="unverified",
        )
        self.device = Device(
            id=uuid4(),
            washroom_id=washroom.id,
            name="ESP32 test device",
            device_key_hash=hashlib.sha256(self.key.encode()).hexdigest(),
            status="unknown",
        )
        sensor = Sensor(
            id=uuid4(),
            device_id=self.device.id,
            sensor_key="mq3",
            model="test",
            sensor_type="MQ-3",
            status="unverified",
            interface_metadata={},
            calibration_metadata={},
        )
        mq135_sensor = Sensor(
            id=uuid4(),
            device_id=self.device.id,
            sensor_key="mq135",
            model="test",
            sensor_type="MQ-135",
            status="unverified",
            interface_metadata={},
            calibration_metadata={},
        )
        self.mq135_sensor_id = mq135_sensor.id
        bme_sensor = Sensor(
            id=uuid4(),
            device_id=self.device.id,
            sensor_key="bme680",
            model="test",
            sensor_type="BME680",
            status="unverified",
            interface_metadata={},
            calibration_metadata={},
        )
        self.bme_sensor_id = bme_sensor.id
        self.session.add_all(
            [
                organization,
                facility,
                washroom,
                self.device,
                sensor,
                mq135_sensor,
                bme_sensor,
                self.notification_recipient,
            ]
        )
        self.session.commit()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def payload(self, sequence=0, mq_value=321):
        return TelemetryRequest(
            sequence=sequence,
            observed_at=datetime.now(UTC),
            firmware_version="0.2.0",
            observations=[
                TelemetryObservation(
                    sensor_key="mq3",
                    metric="analog_raw",
                    value=mq_value,
                    unit="count",
                    quality="uncalibrated",
                    metadata={"boot_id": "AA01", "device_sequence": sequence},
                ),
                TelemetryObservation(
                    sensor_key="mq135",
                    metric="relative_index",
                    value=42,
                    unit="1",
                    quality="uncalibrated",
                    metadata={"source": "esp32_usb_serial"},
                ),
                TelemetryObservation(
                    sensor_key="bme680",
                    metric="temperature_c",
                    value=None,
                    unit="Cel",
                    quality="missing",
                    metadata={"source": "esp32_usb_serial"},
                ),
            ],
        )

    def test_authenticated_event_and_observations_persist_with_quality(self):
        receipt = _accept_telemetry(self.payload(), self.key, self.session)
        self.assertFalse(receipt.duplicate)
        self.assertEqual(receipt.source_mode, "live_hardware")
        event = self.session.get(TelemetryEvent, receipt.telemetry_event_id)
        self.assertEqual(event.device_id, self.device.id)
        readings = list(
            self.session.scalars(
                select(SensorReading).where(SensorReading.telemetry_event_id == event.id)
            )
        )
        mq = next(item for item in readings if item.metric == "analog_raw")
        missing_bme = next(item for item in readings if item.metric == "temperature_c")
        self.assertEqual(mq.raw_value, Decimal("321.000000"))
        self.assertEqual(mq.quality, "uncalibrated")
        self.assertEqual(
            mq.sensor_id, self.session.scalar(select(Sensor.id).where(Sensor.sensor_key == "mq3"))
        )
        self.assertIsNone(missing_bme.raw_value)
        self.assertEqual(missing_bme.quality, "missing")
        score = self.session.scalar(
            select(HygieneScore).where(HygieneScore.washroom_id == self.device.washroom_id)
        )
        self.assertIsNone(score.value)
        self.assertEqual(score.classification, "unknown")
        self.assertEqual(score.quality, "uncalibrated")
        self.assertEqual(score.source_mode, "live_hardware")
        score_inputs = list(
            self.session.scalars(select(ScoreInput).where(ScoreInput.hygiene_score_id == score.id))
        )
        self.assertEqual(len(score_inputs), 1)
        self.assertIsNone(score_inputs[0].contribution)

    def test_exact_retry_is_idempotent_and_changed_retry_conflicts(self):
        first_payload = self.payload()
        first = _accept_telemetry(first_payload, self.key, self.session)
        duplicate = _accept_telemetry(first_payload, self.key, self.session)
        self.assertTrue(duplicate.duplicate)
        self.assertEqual(duplicate.telemetry_event_id, first.telemetry_event_id)
        with self.assertRaises(HTTPException) as error:
            _accept_telemetry(self.payload(mq_value=400), self.key, self.session)
        self.assertEqual(error.exception.status_code, 409)
        event_count = self.session.scalar(select(func.count()).select_from(TelemetryEvent))
        self.assertEqual(event_count, 1)
        score_count = self.session.scalar(select(func.count()).select_from(HygieneScore))
        self.assertEqual(score_count, 1)

    def test_bad_key_and_unseen_out_of_order_sequence_are_rejected(self):
        with self.assertRaises(HTTPException) as auth_error:
            _accept_telemetry(self.payload(), "bad", self.session)
        self.assertEqual(auth_error.exception.status_code, 401)
        _accept_telemetry(self.payload(sequence=2), self.key, self.session)
        with self.assertRaises(HTTPException) as order_error:
            _accept_telemetry(self.payload(sequence=1), self.key, self.session)
        self.assertEqual(order_error.exception.status_code, 409)

    def test_relative_index_input_is_limited_to_its_normalized_scale(self):
        with self.assertRaises(ValidationError):
            TelemetryObservation(sensor_key="mq135", metric="relative_index", value=101, unit="1")
        with self.assertRaises(ValidationError):
            TelemetryObservation(sensor_key="mq135", metric="relative_index", value=-1, unit="1")

    def test_nonvalid_channel_states_can_be_stored_without_inventing_a_value(self):
        for quality in ("missing", "invalid", "stale", "warming_up", "uncalibrated"):
            observation = TelemetryObservation(
                sensor_key="bme680", metric="gas_resistance_ohm", value=None,
                unit="Ohm", quality=quality,
            )
            self.assertIsNone(observation.value)
            self.assertEqual(observation.quality, quality)
        with self.assertRaises(ValidationError):
            TelemetryObservation(
                sensor_key="bme680", metric="gas_resistance_ohm", value=None,
                unit="Ohm", quality="valid",
            )
        with self.assertRaises(ValidationError):
            TelemetryObservation(
                sensor_key="bme680", metric="gas_resistance_ohm", value=1000,
                unit="Ohm", quality="missing",
            )

    def test_duplicate_sensor_metric_in_one_event_is_rejected(self):
        payload = self.payload()
        duplicate = TelemetryObservation(
            sensor_key="mq135",
            metric="relative_index",
            value=12,
            unit="1",
            quality="uncalibrated",
        )
        data = payload.model_dump()
        data["observations"].append(duplicate.model_dump())
        with self.assertRaises(ValidationError):
            TelemetryRequest.model_validate(data)

    def test_current_esp32_envelope_maps_into_backend_without_changing_mq_adc(self):
        firmware_record = {
            "type": "telemetry",
            "schema_version": 1,
            "device_id": "ESP32-WASH-001",
            "boot_id": "A1B2C3D4",
            "sequence": 17,
            "uptime_ms": 34000,
            "mq135_raw": 507,
            "mq3_raw": 738,
            "mq135_relative_index": 12.38,
            "mq3_relative_index": 18.02,
            "mq135_pin_voltage_v": 0.409,
            "mq3_pin_voltage_v": 0.595,
            "bme680_simulated": False,
            "bme680_valid": False,
            "bme680_gas_valid": False,
            "bme680_heater_stable": False,
        }
        mapped = map_firmware_record(
            firmware_record,
            gateway_sequence=0,
            firmware_version="0.2.0",
            observed_at=datetime.now(UTC),
        )
        request = TelemetryRequest.model_validate(mapped)
        receipt = _accept_telemetry(request, self.key, self.session)
        readings = list(
            self.session.scalars(
                select(SensorReading).where(
                    SensorReading.telemetry_event_id == receipt.telemetry_event_id,
                    SensorReading.metric == "analog_raw",
                )
            )
        )
        by_sensor = {item.sensor_key: item.raw_value for item in readings}
        self.assertEqual(by_sensor["mq135"], Decimal("507.000000"))
        self.assertEqual(by_sensor["mq3"], Decimal("738.000000"))

    def test_numeric_score_uses_calibrated_mq135_not_external_context(self):
        sensor = self.session.get(Sensor, self.mq135_sensor_id)
        sensor.calibration_metadata = {
            "calibration_version": "mq135-campus-v1",
            "baseline_index": 10,
            "attention_index": 50,
            "approval": {
                "status": "approved",
                "approved_by": "review-board-reference",
                "approved_at": "2026-10-01T00:00:00Z",
            },
        }
        score_settings = Settings(
            _env_file=None,
            hygiene_score_clean_min=80,
            hygiene_score_moderate_min=50,
            hygiene_score_bands_version="campus-bands-v1",
            hygiene_score_approved_by="review-board-reference",
        )
        outdoor_time = datetime.now(UTC)
        common_environment = {
            "facility_id": self.facility_id,
            "scope": "modeled_outdoor_facility_context",
            "observed_at": outdoor_time,
            "retrieved_at": outdoor_time,
            "requested_latitude": Decimal("12.9716"),
            "requested_longitude": Decimal("77.5946"),
            "provider_grid_latitude": Decimal("13.0000"),
            "provider_grid_longitude": Decimal("77.5000"),
            "quality": "valid",
        }
        self.session.add_all(
            [
                FacilityEnvironmentObservation(
                    id=uuid4(),
                    provider="open_meteo_weather",
                    metric="temperature_2m",
                    value=Decimal("27.2"),
                    unit="°C",
                    provider_interval_seconds=900,
                    **common_environment,
                ),
                FacilityEnvironmentObservation(
                    id=uuid4(),
                    provider="open_meteo_air_quality",
                    metric="us_aqi",
                    value=Decimal("118"),
                    unit="USAQI",
                    provider_interval_seconds=3600,
                    **common_environment,
                ),
            ]
        )
        with patch("app.services.scoring.get_settings", return_value=score_settings):
            _accept_telemetry(self.payload(), self.key, self.session)
        score = self.session.scalar(
            select(HygieneScore).where(HygieneScore.washroom_id == self.device.washroom_id)
        )
        self.assertEqual(score.id is not None, True)
        self.assertEqual(score.value, 20, score.explanation)
        self.assertEqual(score.classification, "dirty")
        self.assertEqual(score.algorithm_version, "hygiene-v1:campus-bands-v1")
        self.assertEqual(score.quality, "valid")
        self.assertEqual(score.source_mode, "live_hardware")
        self.assertIsNotNone(score.calculated_at)
        score_input = self.session.scalar(
            select(ScoreInput).where(ScoreInput.hygiene_score_id == score.id)
        )
        self.assertEqual(score_input.contribution, Decimal("80.0"))
        self.assertEqual(score_input.weight, Decimal("1.0"))
        linked_reading = self.session.get(SensorReading, score_input.sensor_reading_id)
        self.assertEqual(linked_reading.sensor_key, "mq135")
        self.assertEqual(
            linked_reading.quality, "uncalibrated"
        )  # source evidence is never rewritten
        self.assertEqual(
            self.session.scalar(
                select(func.count())
                .select_from(ScoreInput)
                .where(ScoreInput.hygiene_score_id == score.id)
            ),
            1,
        )

    def test_boolean_sensor_value_is_rejected_before_event_persistence(self):
        with self.assertRaises(ValidationError):
            TelemetryObservation(
                sensor_key="mq135",
                metric="relative_index",
                value=True,
                unit="1",
                quality="valid",
            )

    def test_paper_fusion_persists_four_channel_score_and_weighted_contributions(self):
        approval = {
            "status": "approved",
            "approved_by": "integration-test-reviewer",
            "approved_at": datetime.now(UTC).isoformat(),
        }
        site_calibration = {
            "version": "site-calibration-test-v1",
            "site_id": str(self.facility_id),
            "approval": approval,
        }
        self.session.get(Sensor, self.mq135_sensor_id).calibration_metadata = {
            "phase5_fusion": {
                **site_calibration,
                "channels": {
                    "relative_index": {
                        "clean_reference": 10,
                        "concern_reference": 50,
                        "dataset_sha256": "a" * 64,
                    }
                },
            }
        }
        self.session.get(Sensor, self.bme_sensor_id).calibration_metadata = {
            "phase5_fusion": {
                **site_calibration,
                "channels": {
                    "gas_resistance_ohm": {
                        "clean_reference": 100_000,
                        "concern_reference": 50_000,
                        "dataset_sha256": "b" * 64,
                    },
                    "relative_humidity_pct": {
                        "clean_reference": 40,
                        "concern_reference": 80,
                        "dataset_sha256": "c" * 64,
                    },
                    "temperature_c": {
                        "clean_reference": 20,
                        "concern_reference": 30,
                        "dataset_sha256": "d" * 64,
                    },
                },
            }
        }
        score_settings = Settings(
            _env_file=None,
            hygiene_score_engine="paper-fusion-v1",
            hygiene_score_clean_min=80,
            hygiene_score_moderate_min=50,
            hygiene_score_bands_version="bands-test-v1",
            hygiene_score_approved_by="integration-test-reviewer",
        )
        with patch("app.services.scoring.get_settings", return_value=score_settings):
            for sequence in range(3):
                payload = TelemetryRequest(
                    sequence=sequence,
                    observed_at=datetime.now(UTC),
                    firmware_version="phase5-test",
                    observations=[
                        TelemetryObservation(
                            sensor_key="mq135", metric="relative_index", value=30,
                            unit="1", quality="uncalibrated",
                        ),
                        TelemetryObservation(
                            sensor_key="bme680", metric="gas_resistance_ohm", value=75_000,
                            unit="Ohm", quality="valid",
                            metadata={"gas_valid": True, "heater_stable": True},
                        ),
                        TelemetryObservation(
                            sensor_key="bme680", metric="relative_humidity_pct", value=60,
                            unit="%", quality="valid",
                        ),
                        TelemetryObservation(
                            sensor_key="bme680", metric="temperature_c", value=25,
                            unit="Cel", quality="valid",
                        ),
                    ],
                )
                _accept_telemetry(payload, self.key, self.session)

        score = self.session.scalar(
            select(HygieneScore)
            .where(HygieneScore.washroom_id == self.device.washroom_id)
            .order_by(HygieneScore.calculated_at.desc())
        )
        self.assertEqual(score.value, 50)
        self.assertEqual(score.classification, "moderate")
        self.assertEqual(score.quality, "valid")
        self.assertTrue(score.algorithm_version.startswith("paper-fusion-v1:"))
        self.assertTrue(any("weighted contribution" in line for line in score.explanation))
        inputs = list(
            self.session.scalars(select(ScoreInput).where(ScoreInput.hygiene_score_id == score.id))
        )
        self.assertEqual(len(inputs), 12)
        self.assertAlmostEqual(sum(float(item.weight) for item in inputs), 1.0)
        self.assertAlmostEqual(sum(float(item.contribution) for item in inputs), 50.0)
        mq_reading = self.session.scalar(
            select(SensorReading).where(
                SensorReading.sensor_key == "mq135",
                SensorReading.metric == "relative_index",
            ).order_by(SensorReading.observed_at.desc())
        )
        self.assertEqual(mq_reading.quality, "uncalibrated")
        self.assertEqual(self.session.scalar(select(func.count()).select_from(Incident)), 0)

    def test_approved_alert_requires_sustained_signal_before_opening_incident(self):
        sensor = self.session.get(Sensor, self.mq135_sensor_id)
        sensor.calibration_metadata = {
            "calibration_version": "mq135-campus-v1",
            "baseline_index": 10,
            "attention_index": 50,
            "alert_index": 40,
            "alert_severity": "high",
            "approval": {
                "status": "approved",
                "approved_by": "review-board-reference",
                "approved_at": "2026-10-01T00:00:00Z",
            },
        }
        base = datetime.now(UTC)
        for sequence in range(13):
            now = base + timedelta(seconds=sequence * 10)
            payload = self.payload(sequence=sequence)
            payload.observed_at = now
            with patch("app.api.telemetry.datetime") as mocked_datetime:
                mocked_datetime.now.return_value = now
                _accept_telemetry(payload, self.key, self.session)
        incidents = list(
            self.session.scalars(
                select(Incident).where(Incident.washroom_id == self.device.washroom_id)
            )
        )
        self.assertEqual(len(incidents), 1)
        self.assertEqual(incidents[0].source_mode, "live_hardware")
        self.assertEqual(incidents[0].severity, "high")
        self.assertEqual(incidents[0].status, "open")
        notifications = list(
            self.session.scalars(
                select(Notification).where(Notification.user_id == self.notification_recipient.id)
            )
        )
        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[0].incident_id, incidents[0].id)


if __name__ == "__main__":
    unittest.main()
