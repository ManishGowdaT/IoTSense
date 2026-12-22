"""Validate and map one ESP32 USB telemetry record to the backend API envelope."""
from __future__ import annotations

import math
import re
from datetime import UTC, datetime
from typing import Any

DEVICE_ID = "ESP32-WASH-001"
BOOT_ID_RE = re.compile(r"^[A-Fa-f0-9]{1,32}$")


class TelemetryMappingError(ValueError):
    """Raised when a serial event cannot safely be submitted as live telemetry."""


def _number(record: dict[str, Any], key: str, low: float, high: float) -> float:
    value = record.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TelemetryMappingError(f"{key} must be numeric")
    numeric = float(value)
    if not math.isfinite(numeric) or not low <= numeric <= high:
        raise TelemetryMappingError(f"{key} is outside the accepted range")
    return numeric


def _observation(
    sensor_key: str,
    metric: str,
    value: float | None,
    unit: str,
    quality: str,
    metadata: dict[str, object],
) -> dict[str, object]:
    return {
        "sensor_key": sensor_key,
        "metric": metric,
        "value": value,
        "unit": unit,
        "quality": quality,
        "metadata": metadata,
    }


def map_firmware_record(
    record: dict[str, Any],
    *,
    gateway_sequence: int,
    firmware_version: str,
    observed_at: datetime | None = None,
) -> dict[str, object]:
    """Map a validated firmware event to POST /api/v1/telemetry.

    The gateway supplies a monotonic device sequence because the board's own
    sequence restarts per boot. The original boot/sequence/uptime remain attached
    to every observation as provenance. No device key or credential is included.
    """
    if record.get("type") != "telemetry" or record.get("schema_version") != 1:
        raise TelemetryMappingError("unsupported telemetry envelope")
    if record.get("device_id") != DEVICE_ID:
        raise TelemetryMappingError("unrecognized firmware device ID")
    if record.get("bme680_simulated") is not False:
        raise TelemetryMappingError("simulated or unspecified sensor records cannot be ingested as live")
    boot_id = record.get("boot_id")
    if not isinstance(boot_id, str) or not BOOT_ID_RE.fullmatch(boot_id):
        raise TelemetryMappingError("boot_id is missing or malformed")

    device_sequence = record.get("sequence")
    uptime_ms = record.get("uptime_ms")
    if isinstance(device_sequence, bool) or not isinstance(device_sequence, int) or device_sequence < 0:
        raise TelemetryMappingError("sequence must be a non-negative integer")
    if isinstance(uptime_ms, bool) or not isinstance(uptime_ms, int) or uptime_ms < 0:
        raise TelemetryMappingError("uptime_ms must be a non-negative integer")
    if isinstance(gateway_sequence, bool) or not isinstance(gateway_sequence, int) or not 0 <= gateway_sequence <= 2_147_483_647:
        raise TelemetryMappingError("gateway_sequence must fit the backend sequence range")
    firmware_version = record.get("firmware_version", firmware_version)
    if not isinstance(firmware_version, str):
        raise TelemetryMappingError("invalid firmware version")
    firmware_version = firmware_version.strip()
    flags = record.get("quality", {})
    if not isinstance(flags, dict):
        raise TelemetryMappingError("invalid channel quality")

    def quality_for(channel: str, available: bool) -> str:
        flag = flags.get(channel, record.get(f"{channel}_quality", "valid"))
        if flag not in ("valid", "invalid", "missing", "warming_up", "stale", "uncalibrated"):
            raise TelemetryMappingError("unsupported channel quality")
        return "missing" if not available and flag == "valid" else flag
    if not firmware_version or len(firmware_version) > 64:
        raise TelemetryMappingError("firmware_version is required")

    provenance = {
        "device_id": DEVICE_ID,
        "boot_id": boot_id,
        "device_sequence": device_sequence,
        "uptime_ms": uptime_ms,
        "source": "esp32_usb_serial",
    }
    for field, upper in (("bme680_heater_temperature_c", 400), ("bme680_heater_duration_ms", 4032)):
        if field in record:
            provenance[field] = _number(record, field, 0, upper)
    if "bme680_heater_enabled" in record:
        if not isinstance(record["bme680_heater_enabled"], bool):
            raise TelemetryMappingError("heater state must be boolean")
        provenance["bme680_heater_enabled"] = record["bme680_heater_enabled"]
    if "bme680_recovery_reason" in record:
        if record["bme680_recovery_reason"] not in ("none", "heated_conversion_failed"):
            raise TelemetryMappingError("unknown BME recovery reason")
        provenance["bme680_recovery_reason"] = record["bme680_recovery_reason"]
    observations: list[dict[str, object]] = []
    for key, raw_key, index_key, voltage_key in (
        ("mq135", "mq135_raw", "mq135_relative_index", "mq135_pin_voltage_v"),
        ("mq3", "mq3_raw", "mq3_relative_index", "mq3_pin_voltage_v"),
    ):
        quality = quality_for(key, True)
        if quality == "missing":
            observations.append(_observation(key, "analog_raw", None, "count", quality, provenance))
            observations.append(_observation(key, "relative_index", None, "1", quality, provenance))
            continue
        count = _number(record, raw_key, 0, 4095)
        if not count.is_integer():
            raise TelemetryMappingError("MQ ADC readings must be integers")
        raw = int(count)
        index = _number(record, index_key, 0, 100)
        voltage = _number(record, voltage_key, 0, 3.3)
        metadata = {**provenance, "relative_index": index, "adc_voltage_v": voltage}
        for suffix, upper in (("adc_mv", 3300), ("average_raw", 4095), ("average_mv", 3300)):
            field = f"{key}_{suffix}"
            if field in record:
                metadata[suffix] = _number(record, field, 0, upper)
        if quality in ("valid", "uncalibrated"):
            quality = "invalid" if raw in (0, 4095) else "uncalibrated"
        observations.append(_observation(key, "analog_raw", raw, "count", quality, metadata))
        observations.append(_observation(key, "relative_index", index, "1", quality, metadata))

    env_valid = record.get("bme680_environment_valid", record.get("bme680_valid")) is True
    gas_valid = (record.get("bme680_gas_valid") is True
                 and record.get("bme680_heater_stable") is True
                 and record.get("bme680_heater_enabled") is not False)
    bme_enabled = record.get("bme680_enabled", True)
    if not isinstance(bme_enabled, bool):
        raise TelemetryMappingError("invalid BME680 acquisition state")
    if not bme_enabled and (env_valid or gas_valid):
        raise TelemetryMappingError("disabled BME680 cannot report valid measurements")
    provenance = {**provenance, "bme680_enabled": bme_enabled}
    env_values: tuple[tuple[str, str, str, float, float, float], ...] = (
        ("temperature_c", "temperature_c", "Cel", -40, 85, 1),
        ("humidity_pct", "relative_humidity_pct", "%", 0, 100, 1),
        ("pressure_hpa", "pressure_pa", "Pa", 300, 1200, 100),
    )
    for source_key, metric, unit, low, high, multiplier in env_values:
        quality = quality_for(source_key.split("_")[0], env_valid)
        if env_valid and quality == "valid":
            if metric == "pressure_pa" and "pressure_pa" in record:
                source_key, low, high, multiplier = "pressure_pa", 30000, 120000, 1
            value = _number(record, source_key, low, high) * multiplier
        else:
            value = None
        observations.append(_observation("bme680", metric, value, unit, quality, provenance))

    gas_quality = quality_for("gas_resistance", gas_valid)
    gas_valid = gas_valid and gas_quality == "valid"
    gas_value = None
    if gas_valid:
        gas_value = (_number(record, "gas_resistance_ohm", 0.001, 1_000_000_000)
                     if "gas_resistance_ohm" in record else
                     _number(record, "gas_resistance_kohm", 0.000001, 1_000_000) * 1000)
    observations.append(_observation(
        "bme680", "gas_resistance_ohm", gas_value, "Ohm", gas_quality,
        {**provenance, "gas_valid": gas_valid, "heater_stable": record.get("bme680_heater_stable") is True},
    ))

    timestamp = observed_at or datetime.now(UTC)
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise TelemetryMappingError("observed_at must be timezone-aware")
    return {
        "sequence": gateway_sequence,
        "observed_at": timestamp.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "firmware_version": firmware_version,
        "observations": observations,
    }
