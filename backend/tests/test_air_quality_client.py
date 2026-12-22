from __future__ import annotations

import json
from datetime import UTC, datetime
from email.message import Message
from unittest.mock import Mock, patch

import pytest

from app.services import air_quality_client
from app.services.air_quality_client import (
    AirQualityProviderError,
    fetch_air_quality,
    fetch_configured_air_quality,
    parse_air_quality_response,
)

NOW = datetime(2026, 12, 22, 17, 0, tzinfo=UTC)
SAMPLE = {
    "pm2_5": 22.2,
    "pm10": 28.6,
    "carbon_monoxide": 376,
    "nitrogen_dioxide": 10.8,
    "sulphur_dioxide": 6.6,
    "ozone": 109,
    "us_aqi": 118,
}


def provider_payload(**overrides: object) -> bytes:
    body: dict[str, object] = {
        "latitude": 13.0,
        "longitude": 77.5,
        "current": {"time": int(NOW.timestamp()) - 3_600, "interval": 3_600, **SAMPLE},
        "current_units": dict(air_quality_client.EXPECTED_UNITS),
    }
    body.update(overrides)
    return json.dumps(body).encode()


def test_parse_preserves_all_modeled_metrics_units_and_provenance() -> None:
    sample = parse_air_quality_response(
        provider_payload(), latitude=12.9716, longitude=77.5946, retrieved_at=NOW
    )
    assert sample.source == "open_meteo_air_quality"
    assert sample.scope == "modeled_outdoor_facility_context"
    assert sample.requested_latitude == 12.9716
    assert sample.provider_grid_latitude == 13
    assert sample.observed_at == datetime(2026, 12, 22, 16, 0, tzinfo=UTC)
    assert sample.retrieved_at == NOW
    assert sample.provider_interval_seconds == 3_600
    assert {key: metric.value for key, metric in sample.metrics.items()} == SAMPLE
    assert all(metric.quality == "valid" for metric in sample.metrics.values())
    assert sample.metrics["pm2_5"].unit == "μg/m³"
    assert sample.metrics["us_aqi"].unit == "USAQI"


@pytest.mark.parametrize(
    "key,value,quality",
    [
        ("pm2_5", None, "missing"),
        ("pm10", "28.6", "invalid"),
        ("carbon_monoxide", float("nan"), "invalid"),
        ("nitrogen_dioxide", -1, "invalid"),
        ("sulphur_dioxide", 1_000_001, "invalid"),
        ("ozone", True, "invalid"),
        ("us_aqi", 1001, "invalid"),
    ],
)
def test_metric_missing_and_invalid_values_are_never_filled(
    key: str, value: object, quality: str
) -> None:
    body = json.loads(provider_payload())
    body["current"][key] = value
    result = parse_air_quality_response(
        json.dumps(body).encode(), latitude=12.9716, longitude=77.5946, retrieved_at=NOW
    )
    metric = result.metrics[key]
    assert metric.quality == quality
    assert metric.value is None


def test_parse_rejects_wrong_units_malformed_large_and_stale_responses() -> None:
    body = json.loads(provider_payload())
    body["current_units"]["carbon_monoxide"] = "ppm"
    with pytest.raises(AirQualityProviderError, match="unit"):
        parse_air_quality_response(
            json.dumps(body).encode(), latitude=12.9716, longitude=77.5946, retrieved_at=NOW
        )
    with pytest.raises(AirQualityProviderError, match="malformed"):
        parse_air_quality_response(b"{broken", latitude=12.9716, longitude=77.5946)
    with pytest.raises(AirQualityProviderError, match="size"):
        parse_air_quality_response(
            b" " * (air_quality_client.MAX_RESPONSE_BYTES + 1),
            latitude=12.9716,
            longitude=77.5946,
        )
    body["current_units"]["carbon_monoxide"] = air_quality_client.POLLUTANT_UNIT
    body["current"]["time"] = int(NOW.timestamp()) - 7_201
    with pytest.raises(AirQualityProviderError, match="stale"):
        parse_air_quality_response(
            json.dumps(body).encode(), latitude=12.9716, longitude=77.5946, retrieved_at=NOW
        )


def test_parse_rejects_future_timestamp_and_invalid_interval() -> None:
    body = json.loads(provider_payload())
    body["current"]["time"] = int(NOW.timestamp()) + 1
    with pytest.raises(AirQualityProviderError, match="future-dated"):
        parse_air_quality_response(
            json.dumps(body).encode(), latitude=12.9716, longitude=77.5946, retrieved_at=NOW
        )
    body["current"]["time"] = int(NOW.timestamp())
    body["current"]["interval"] = 0
    with pytest.raises(AirQualityProviderError, match="interval"):
        parse_air_quality_response(
            json.dumps(body).encode(), latitude=12.9716, longitude=77.5946, retrieved_at=NOW
        )


def test_fetch_uses_independent_fixed_endpoint_and_retries() -> None:
    response = Mock()
    response.status = 200
    response.geturl.return_value = air_quality_client.AIR_QUALITY_ENDPOINT
    response.headers = Message()
    response.headers["Content-Type"] = "application/json"
    response.read.return_value = provider_payload()
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    with (
        patch.object(
            air_quality_client, "urlopen", side_effect=[OSError("temporary"), response]
        ) as open_url,
        patch.object(air_quality_client, "_now_utc", return_value=NOW),
        patch.object(air_quality_client.time, "sleep"),
    ):
        result = fetch_air_quality(12.9716, 77.5946, timeout_seconds=2)
    assert result.source == "open_meteo_air_quality"
    assert open_url.call_count == 2
    request = open_url.call_args.args[0]
    assert request.full_url.startswith(air_quality_client.AIR_QUALITY_ENDPOINT + "?")
    assert "current=pm2_5%2Cpm10" in request.full_url


def test_fetch_has_bounded_retries_and_rejects_unapproved_redirect() -> None:
    with (
        patch.object(air_quality_client, "urlopen", side_effect=OSError("offline")) as open_url,
        patch.object(air_quality_client.time, "sleep"),
    ):
        with pytest.raises(AirQualityProviderError, match="bounded retries"):
            fetch_air_quality(12.9716, 77.5946)
    assert open_url.call_count == 2

    response = Mock()
    response.status = 200
    response.geturl.return_value = "https://unapproved.example/air"
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    with patch.object(air_quality_client, "urlopen", return_value=response):
        with pytest.raises(AirQualityProviderError, match="redirected"):
            fetch_air_quality(12.9716, 77.5946, attempts=1)


def test_configured_fetch_is_disabled_by_default() -> None:
    settings = Mock(external_weather_enabled=False)
    with patch.object(air_quality_client, "fetch_air_quality") as fetch:
        assert fetch_configured_air_quality(settings) is None
    fetch.assert_not_called()
