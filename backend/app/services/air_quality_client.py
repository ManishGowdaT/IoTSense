"""Validated Open-Meteo modeled outdoor air-quality context."""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from app.core.config import Settings

AIR_QUALITY_ENDPOINT = "https://air-quality-api.open-meteo.com/v1/air-quality"
MAX_RESPONSE_BYTES = 24_576
MAX_ATTEMPTS = 2
POLLUTANT_UNIT = "μg/m³"
AQI_UNIT = "USAQI"
EXPECTED_UNITS = {
    "pm2_5": POLLUTANT_UNIT,
    "pm10": POLLUTANT_UNIT,
    "carbon_monoxide": POLLUTANT_UNIT,
    "nitrogen_dioxide": POLLUTANT_UNIT,
    "sulphur_dioxide": POLLUTANT_UNIT,
    "ozone": POLLUTANT_UNIT,
    "us_aqi": AQI_UNIT,
}


class AirQualityProviderError(RuntimeError):
    """The provider request failed or returned an unusable air-quality sample."""


@dataclass(frozen=True)
class AirQualityMetric:
    value: float | None
    unit: str
    quality: Literal["valid", "missing", "invalid"]


@dataclass(frozen=True)
class AirQualityObservation:
    source: str
    scope: str
    requested_latitude: float
    requested_longitude: float
    provider_grid_latitude: float
    provider_grid_longitude: float
    observed_at: datetime
    retrieved_at: datetime
    provider_interval_seconds: int
    metrics: dict[str, AirQualityMetric]


def _now_utc() -> datetime:
    return datetime.now(UTC)


def _parse_payload(payload: bytes) -> dict[str, Any]:
    if not payload or len(payload) > MAX_RESPONSE_BYTES:
        raise AirQualityProviderError("Provider response size is invalid.")
    try:
        result = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AirQualityProviderError("Provider returned malformed JSON.") from exc
    if not isinstance(result, dict):
        raise AirQualityProviderError("Provider response must be a JSON object.")
    return result


def _number(value: Any, key: str) -> AirQualityMetric:
    unit = EXPECTED_UNITS[key]
    if value is None:
        return AirQualityMetric(value=None, unit=unit, quality="missing")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return AirQualityMetric(value=None, unit=unit, quality="invalid")
    parsed = float(value)
    maximum = 1000 if key == "us_aqi" else 1_000_000
    if not math.isfinite(parsed) or not 0 <= parsed <= maximum:
        return AirQualityMetric(value=None, unit=unit, quality="invalid")
    return AirQualityMetric(value=parsed, unit=unit, quality="valid")


def parse_air_quality_response(
    payload: bytes,
    *,
    latitude: float,
    longitude: float,
    retrieved_at: datetime | None = None,
) -> AirQualityObservation:
    """Parse modeled outdoor current conditions without converting units or filling gaps."""
    body = _parse_payload(payload)
    current = body.get("current")
    units = body.get("current_units")
    if not isinstance(current, dict) or not isinstance(units, dict):
        raise AirQualityProviderError("Provider response is missing current values or units.")
    for key, expected in EXPECTED_UNITS.items():
        if units.get(key) != expected:
            raise AirQualityProviderError(f"Provider returned unexpected unit for {key}.")

    timestamp = current.get("time")
    interval = current.get("interval")
    if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)):
        raise AirQualityProviderError("Provider returned invalid current time.")
    if isinstance(interval, bool) or not isinstance(interval, int) or not 1 <= interval <= 86_400:
        raise AirQualityProviderError("Provider returned invalid sampling interval.")
    try:
        observed_at = datetime.fromtimestamp(timestamp, tz=UTC)
    except (OverflowError, OSError, ValueError) as exc:
        raise AirQualityProviderError("Provider returned invalid current time.") from exc

    now = retrieved_at or _now_utc()
    if now.tzinfo is None:
        raise AirQualityProviderError("Retrieval time must include a timezone.")
    now = now.astimezone(UTC)
    if observed_at > now.replace(microsecond=0):
        raise AirQualityProviderError("Provider current value is future-dated.")
    if (now - observed_at).total_seconds() > max(interval * 2, 900):
        raise AirQualityProviderError("Provider current value is stale.")

    grid_latitude = body.get("latitude")
    grid_longitude = body.get("longitude")
    for value, low, high, name in (
        (latitude, -90, 90, "requested latitude"),
        (longitude, -180, 180, "requested longitude"),
        (grid_latitude, -90, 90, "provider latitude"),
        (grid_longitude, -180, 180, "provider longitude"),
    ):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise AirQualityProviderError(f"Provider returned invalid {name}.")
        if not math.isfinite(value) or not low <= value <= high:
            raise AirQualityProviderError(f"Provider returned invalid {name}.")

    return AirQualityObservation(
        source="open_meteo_air_quality",
        scope="modeled_outdoor_facility_context",
        requested_latitude=float(latitude),
        requested_longitude=float(longitude),
        provider_grid_latitude=float(grid_latitude),
        provider_grid_longitude=float(grid_longitude),
        observed_at=observed_at,
        retrieved_at=now,
        provider_interval_seconds=interval,
        metrics={key: _number(current.get(key), key) for key in EXPECTED_UNITS},
    )


def fetch_air_quality(
    latitude: float,
    longitude: float,
    *,
    timeout_seconds: float = 8.0,
    attempts: int = MAX_ATTEMPTS,
) -> AirQualityObservation:
    """Fetch one bounded modeled-current air-quality sample from Open-Meteo."""
    if isinstance(latitude, bool) or not math.isfinite(latitude) or not -90 <= latitude <= 90:
        raise ValueError("latitude must be between -90 and 90")
    if isinstance(longitude, bool) or not math.isfinite(longitude) or not -180 <= longitude <= 180:
        raise ValueError("longitude must be between -180 and 180")
    if (
        isinstance(timeout_seconds, bool)
        or not math.isfinite(timeout_seconds)
        or not 0 < timeout_seconds <= 30
    ):
        raise ValueError("timeout_seconds must be in (0, 30]")
    if isinstance(attempts, bool) or not 1 <= attempts <= MAX_ATTEMPTS:
        raise ValueError(f"attempts must be between 1 and {MAX_ATTEMPTS}")

    query = urlencode(
        {
            "latitude": latitude,
            "longitude": longitude,
            "current": ",".join(EXPECTED_UNITS),
            "timezone": "UTC",
            "timeformat": "unixtime",
        }
    )
    request = Request(
        f"{AIR_QUALITY_ENDPOINT}?{query}",
        headers={"Accept": "application/json", "User-Agent": "IoTSense/phase-3"},
        method="GET",
    )
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            with urlopen(request, timeout=timeout_seconds) as response:
                if response.status != 200:
                    raise AirQualityProviderError("Provider returned a non-success status.")
                final_url = urlsplit(response.geturl())
                if (
                    final_url.scheme != "https"
                    or final_url.hostname != "air-quality-api.open-meteo.com"
                ):
                    raise AirQualityProviderError(
                        "Provider redirected outside the approved HTTPS host."
                    )
                if response.headers.get_content_type() != "application/json":
                    raise AirQualityProviderError("Provider returned a non-JSON content type.")
                payload = response.read(MAX_RESPONSE_BYTES + 1)
            return parse_air_quality_response(
                payload, latitude=latitude, longitude=longitude, retrieved_at=_now_utc()
            )
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(0.1)
    raise AirQualityProviderError(
        "Air-quality provider request failed after bounded retries."
    ) from last_error


def fetch_configured_air_quality(settings: Settings) -> AirQualityObservation | None:
    """Fetch only when external weather context is explicitly enabled."""
    if not settings.external_weather_enabled:
        return None
    return fetch_air_quality(
        settings.facility_latitude,
        settings.facility_longitude,
        timeout_seconds=settings.weather_request_timeout_seconds,
    )
