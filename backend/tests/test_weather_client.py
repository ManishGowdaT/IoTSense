from __future__ import annotations

import json
from datetime import UTC, datetime
from email.message import Message
from unittest.mock import Mock, patch

import pytest

from app.services import weather_client
from app.services.weather_client import (
    WeatherProviderError,
    fetch_configured_weather,
    fetch_weather,
    parse_weather_response,
)

NOW = datetime(2026, 12, 22, 17, 0, tzinfo=UTC)


def provider_payload(**overrides: object) -> bytes:
    body: dict[str, object] = {
        "latitude": 13.0,
        "longitude": 77.5,
        "current": {
            "time": int(NOW.timestamp()) - 900,
            "interval": 900,
            "temperature_2m": 27.2,
            "relative_humidity_2m": 35,
            "surface_pressure": 914.2,
        },
        "current_units": {
            "temperature_2m": "°C",
            "relative_humidity_2m": "%",
            "surface_pressure": "hPa",
        },
    }
    body.update(overrides)
    return json.dumps(body).encode()


def test_parse_weather_preserves_modeled_scope_units_and_utc_times() -> None:
    observation = parse_weather_response(
        provider_payload(), latitude=12.9716, longitude=77.5946, retrieved_at=NOW
    )
    assert observation.source == "open_meteo_weather"
    assert observation.scope == "modeled_outdoor_facility_context"
    assert observation.observed_at == datetime(2026, 12, 22, 16, 45, tzinfo=UTC)
    assert observation.retrieved_at == NOW
    assert observation.provider_interval_seconds == 900
    assert observation.temperature_c == 27.2
    assert observation.relative_humidity_percent == 35
    assert observation.surface_pressure_hpa == 914.2
    assert observation.requested_latitude == 12.9716
    assert observation.requested_longitude == 77.5946
    assert observation.provider_grid_latitude == 13.0
    assert observation.provider_grid_longitude == 77.5


@pytest.mark.parametrize(
    "field,value",
    [
        ("temperature_2m", None),
        ("temperature_2m", float("nan")),
        ("temperature_2m", 100),
        ("relative_humidity_2m", 101),
        ("surface_pressure", 0),
    ],
)
def test_parse_rejects_missing_nonfinite_and_out_of_range_values(field: str, value: object) -> None:
    body = json.loads(provider_payload())
    body["current"][field] = value
    with pytest.raises(WeatherProviderError):
        parse_weather_response(
            json.dumps(body).encode(), latitude=12.9, longitude=77.6, retrieved_at=NOW
        )


def test_parse_rejects_wrong_units_malformed_and_oversized_payloads() -> None:
    body = json.loads(provider_payload())
    body["current_units"]["surface_pressure"] = "Pa"
    with pytest.raises(WeatherProviderError, match="unit"):
        parse_weather_response(
            json.dumps(body).encode(), latitude=12.9, longitude=77.6, retrieved_at=NOW
        )
    with pytest.raises(WeatherProviderError, match="malformed"):
        parse_weather_response(b"{bad", latitude=12.9, longitude=77.6, retrieved_at=NOW)
    with pytest.raises(WeatherProviderError, match="size"):
        parse_weather_response(
            b" " * (weather_client.MAX_RESPONSE_BYTES + 1),
            latitude=12.9,
            longitude=77.6,
            retrieved_at=NOW,
        )


def test_parse_rejects_future_or_stale_provider_time() -> None:
    body = json.loads(provider_payload())
    body["current"]["time"] = int(NOW.timestamp()) + 60
    with pytest.raises(WeatherProviderError, match="future-dated"):
        parse_weather_response(
            json.dumps(body).encode(), latitude=12.9, longitude=77.6, retrieved_at=NOW
        )
    body["current"]["time"] = int(NOW.timestamp()) - 1_801
    with pytest.raises(WeatherProviderError, match="stale"):
        parse_weather_response(
            json.dumps(body).encode(), latitude=12.9, longitude=77.6, retrieved_at=NOW
        )


def test_fetch_uses_fixed_endpoint_and_retries_once() -> None:
    response = Mock()
    response.status = 200
    response.geturl.return_value = weather_client.WEATHER_ENDPOINT
    headers = Message()
    headers["Content-Type"] = "application/json"
    response.headers = headers
    response.read.return_value = provider_payload()
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    with (
        patch.object(
            weather_client, "urlopen", side_effect=[OSError("temporary"), response]
        ) as open_url,
        patch.object(weather_client, "_utc_now", return_value=NOW),
    ):
        with patch.object(weather_client.time, "sleep"):
            observation = fetch_weather(12.9716, 77.5946, timeout_seconds=2)
    assert observation.scope == "modeled_outdoor_facility_context"
    assert open_url.call_count == 2
    request = open_url.call_args.args[0]
    assert request.full_url.startswith(weather_client.WEATHER_ENDPOINT + "?")
    assert "timezone=UTC" in request.full_url


def test_fetch_fails_after_bounded_retry_and_rejects_invalid_configuration() -> None:
    with patch.object(weather_client, "urlopen", side_effect=OSError("offline")) as open_url:
        with patch.object(weather_client.time, "sleep"):
            with pytest.raises(WeatherProviderError, match="bounded retries"):
                fetch_weather(12.9, 77.6)
    assert open_url.call_count == 2
    with pytest.raises(ValueError):
        fetch_weather(91, 77.6)
    with pytest.raises(ValueError):
        fetch_weather(12.9, 77.6, attempts=3)


def test_fetch_rejects_redirect_outside_approved_host() -> None:
    response = Mock()
    response.status = 200
    response.geturl.return_value = "https://unapproved.example/weather"
    response.headers = Message()
    response.headers["Content-Type"] = "application/json"
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    with patch.object(weather_client, "urlopen", return_value=response):
        with pytest.raises(WeatherProviderError, match="redirected"):
            fetch_weather(12.9716, 77.5946, attempts=1)


def test_configured_fetch_is_opt_in() -> None:
    settings = Mock(external_weather_enabled=False)
    with patch.object(weather_client, "fetch_weather") as fetch:
        assert fetch_configured_weather(settings) is None
    fetch.assert_not_called()
