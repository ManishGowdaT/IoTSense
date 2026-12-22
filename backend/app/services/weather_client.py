"""Validated access to Open-Meteo outdoor weather context.

These observations describe the configured facility area. They are not device or
washroom measurements and must not be written as ESP32/BME680 telemetry.
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from app.core.config import Settings

WEATHER_ENDPOINT = "https://api.open-meteo.com/v1/forecast"
MAX_RESPONSE_BYTES = 16_384
MAX_ATTEMPTS = 2


class WeatherProviderError(RuntimeError):
    """The provider request failed or returned an invalid weather sample."""


@dataclass(frozen=True)
class WeatherObservation:
    source: str
    scope: str
    requested_latitude: float
    requested_longitude: float
    provider_grid_latitude: float
    provider_grid_longitude: float
    observed_at: datetime
    retrieved_at: datetime
    provider_interval_seconds: int
    temperature_c: float
    relative_humidity_percent: float
    surface_pressure_hpa: float


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _finite_number(value: Any, name: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise WeatherProviderError(f"Provider returned invalid {name}.")
    converted = float(value)
    if not math.isfinite(converted) or not minimum <= converted <= maximum:
        raise WeatherProviderError(f"Provider returned out-of-range {name}.")
    return converted


def _decode_payload(payload: bytes) -> dict[str, Any]:
    if not payload or len(payload) > MAX_RESPONSE_BYTES:
        raise WeatherProviderError("Provider response size is invalid.")
    try:
        result = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WeatherProviderError("Provider returned malformed JSON.") from exc
    if not isinstance(result, dict):
        raise WeatherProviderError("Provider response must be a JSON object.")
    return result


def parse_weather_response(
    payload: bytes,
    *,
    latitude: float,
    longitude: float,
    retrieved_at: datetime | None = None,
) -> WeatherObservation:
    """Validate Open-Meteo current fields, source units and Unix UTC timestamp."""
    body = _decode_payload(payload)
    current = body.get("current")
    units = body.get("current_units")
    if not isinstance(current, dict) or not isinstance(units, dict):
        raise WeatherProviderError("Provider response is missing current values or units.")

    expected_units = {
        "temperature_2m": "°C",
        "relative_humidity_2m": "%",
        "surface_pressure": "hPa",
    }
    for field, unit in expected_units.items():
        if units.get(field) != unit:
            raise WeatherProviderError(f"Provider returned unexpected unit for {field}.")

    timestamp = current.get("time")
    if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)):
        raise WeatherProviderError("Provider returned invalid current time.")
    try:
        observed_at = datetime.fromtimestamp(timestamp, tz=UTC)
    except (OverflowError, OSError, ValueError) as exc:
        raise WeatherProviderError("Provider returned invalid current time.") from exc

    # `current.interval` is the sampling interval in Open-Meteo's current block.
    interval = current.get("interval")
    if isinstance(interval, bool) or not isinstance(interval, int) or not 1 <= interval <= 86_400:
        raise WeatherProviderError("Provider returned invalid sampling interval.")

    now = retrieved_at or _utc_now()
    if now.tzinfo is None:
        raise WeatherProviderError("Retrieval time must include a timezone.")
    now = now.astimezone(UTC)
    stale_after_seconds = max(interval * 2, 900)
    age_seconds = (now - observed_at).total_seconds()
    if observed_at > now.replace(microsecond=0) or age_seconds > stale_after_seconds:
        raise WeatherProviderError("Provider current value is future-dated or stale.")

    return WeatherObservation(
        source="open_meteo_weather",
        scope="modeled_outdoor_facility_context",
        requested_latitude=_finite_number(latitude, "requested latitude", -90, 90),
        requested_longitude=_finite_number(longitude, "requested longitude", -180, 180),
        provider_grid_latitude=_finite_number(body.get("latitude"), "latitude", -90, 90),
        provider_grid_longitude=_finite_number(body.get("longitude"), "longitude", -180, 180),
        observed_at=observed_at,
        retrieved_at=now,
        provider_interval_seconds=interval,
        temperature_c=_finite_number(current.get("temperature_2m"), "temperature", -90, 60),
        relative_humidity_percent=_finite_number(
            current.get("relative_humidity_2m"), "relative humidity", 0, 100
        ),
        surface_pressure_hpa=_finite_number(
            current.get("surface_pressure"), "surface pressure", 300, 1100
        ),
    )


def fetch_weather(
    latitude: float,
    longitude: float,
    *,
    timeout_seconds: float = 8.0,
    attempts: int = MAX_ATTEMPTS,
) -> WeatherObservation:
    """Fetch one bounded Open-Meteo sample from a fixed HTTPS endpoint."""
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
    if not 1 <= attempts <= MAX_ATTEMPTS:
        raise ValueError(f"attempts must be between 1 and {MAX_ATTEMPTS}")

    query = urlencode(
        {
            "latitude": latitude,
            "longitude": longitude,
            "current": "temperature_2m,relative_humidity_2m,surface_pressure",
            "timezone": "UTC",
            "timeformat": "unixtime",
        }
    )
    request = Request(
        f"{WEATHER_ENDPOINT}?{query}",
        headers={"Accept": "application/json", "User-Agent": "IoTSense/phase-2"},
        method="GET",
    )
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            with urlopen(request, timeout=timeout_seconds) as response:
                if response.status != 200:
                    raise WeatherProviderError("Provider returned a non-success status.")
                final_url = urlsplit(response.geturl())
                if final_url.scheme != "https" or final_url.hostname != "api.open-meteo.com":
                    raise WeatherProviderError(
                        "Provider redirected outside the approved HTTPS host."
                    )
                content_type = response.headers.get_content_type()
                if content_type != "application/json":
                    raise WeatherProviderError("Provider returned a non-JSON content type.")
                payload = response.read(MAX_RESPONSE_BYTES + 1)
            return parse_weather_response(
                payload, latitude=latitude, longitude=longitude, retrieved_at=_utc_now()
            )
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(0.1)
    raise WeatherProviderError(
        "Weather provider request failed after bounded retries."
    ) from last_error


def fetch_configured_weather(settings: Settings) -> WeatherObservation | None:
    """Fetch only when external weather was explicitly enabled in backend settings."""
    if not settings.external_weather_enabled:
        return None
    return fetch_weather(
        settings.facility_latitude,
        settings.facility_longitude,
        timeout_seconds=settings.weather_request_timeout_seconds,
    )
