from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch

from app.core.config import Settings
from app.services.air_quality_client import AirQualityMetric, AirQualityObservation
from app.services.environment_context import ExternalEnvironmentAcquirer
from app.services.weather_client import WeatherObservation

NOW = datetime(2026, 12, 22, 17, 0, tzinfo=UTC)


def settings() -> Settings:
    return Settings(
        _env_file=None,
        external_weather_enabled=True,
        weather_refresh_seconds=300,
        air_quality_refresh_seconds=900,
    )


def weather_sample(at: datetime = NOW) -> WeatherObservation:
    return WeatherObservation(
        source="open_meteo_weather",
        scope="modeled_outdoor_facility_context",
        requested_latitude=12.9716,
        requested_longitude=77.5946,
        provider_grid_latitude=13.0,
        provider_grid_longitude=77.5,
        observed_at=at,
        retrieved_at=at,
        provider_interval_seconds=900,
        temperature_c=27.2,
        relative_humidity_percent=35,
        surface_pressure_hpa=914.2,
    )


def air_quality_sample(at: datetime = NOW) -> AirQualityObservation:
    return AirQualityObservation(
        source="open_meteo_air_quality",
        scope="modeled_outdoor_facility_context",
        requested_latitude=12.9716,
        requested_longitude=77.5946,
        provider_grid_latitude=13.0,
        provider_grid_longitude=77.5,
        observed_at=at,
        retrieved_at=at,
        provider_interval_seconds=3600,
        metrics={
            "pm2_5": AirQualityMetric(22.2, "μg/m³", "valid"),
            "pm10": AirQualityMetric(28.6, "μg/m³", "valid"),
            "carbon_monoxide": AirQualityMetric(376, "μg/m³", "valid"),
            "nitrogen_dioxide": AirQualityMetric(10.8, "μg/m³", "valid"),
            "sulphur_dioxide": AirQualityMetric(6.6, "μg/m³", "valid"),
            "ozone": AirQualityMetric(109, "μg/m³", "valid"),
            "us_aqi": AirQualityMetric(118, "USAQI", "valid"),
        },
    )


def test_initial_context_has_explicit_missing_provider_states() -> None:
    result = ExternalEnvironmentAcquirer(settings()).snapshot(now=NOW)
    assert result["contract_version"] == "environment-context-v1"
    assert result["weather"]["status"] == "missing"
    assert result["air_quality"]["status"] == "missing"
    assert result["weather"]["observation"] is None
    assert result["air_quality"]["observation"] is None


def test_weather_and_air_quality_are_acquired_and_reported_independently() -> None:
    weather_fetch = Mock(return_value=weather_sample())
    air_fetch = Mock(side_effect=RuntimeError("provider unavailable"))
    context = ExternalEnvironmentAcquirer(
        settings(), weather_fetcher=weather_fetch, air_quality_fetcher=air_fetch
    )
    context.refresh_weather()
    context.refresh_air_quality()
    result = context.snapshot(now=NOW + timedelta(seconds=1))
    assert result["weather"]["status"] == "valid"
    assert result["weather"]["source"] == "open_meteo_weather"
    assert result["weather"]["observation"]["temperature_c"] == 27.2
    assert result["air_quality"]["status"] == "error"
    assert result["air_quality"]["error_code"] == "provider_unavailable"
    assert result["air_quality"]["observation"] is None
    weather_fetch.assert_called_once_with()
    air_fetch.assert_called_once_with()


def test_successful_refresh_invokes_sink_without_turning_sink_failure_into_provider_failure() -> (
    None
):
    weather_fetch = Mock(return_value=weather_sample())
    sink = Mock(side_effect=RuntimeError("database unavailable"))
    context = ExternalEnvironmentAcquirer(
        settings(), weather_fetcher=weather_fetch, snapshot_sink=sink
    )
    context.refresh_weather()
    result = context.snapshot(now=NOW)
    assert result["weather"]["status"] == "valid"
    assert result["persistence"]["status"] == "error"
    assert result["weather"]["observation"]["temperature_c"] == 27.2
    sink.assert_called_once()


def test_provider_reconnect_clears_error_without_changing_other_source() -> None:
    air_fetch = Mock(side_effect=[RuntimeError("offline"), air_quality_sample()])
    weather_fetch = Mock(return_value=weather_sample())
    context = ExternalEnvironmentAcquirer(
        settings(), weather_fetcher=weather_fetch, air_quality_fetcher=air_fetch
    )
    context.refresh_weather()
    context.refresh_air_quality()
    assert context.snapshot(now=NOW)["air_quality"]["status"] == "error"
    context.refresh_air_quality()
    result = context.snapshot(now=NOW + timedelta(seconds=1))
    assert result["air_quality"]["status"] == "valid"
    assert result["air_quality"]["observation"]["metrics"]["us_aqi"]["value"] == 118
    assert result["weather"]["status"] == "valid"
    assert result["air_quality"]["error_code"] is None


def test_observations_transition_to_stale_without_substituting_data() -> None:
    context = ExternalEnvironmentAcquirer(
        settings(),
        weather_fetcher=lambda: weather_sample(NOW - timedelta(minutes=40)),
        air_quality_fetcher=lambda: air_quality_sample(NOW - timedelta(hours=2)),
    )
    context.refresh_weather()
    context.refresh_air_quality()
    result = context.snapshot(now=NOW)
    assert result["weather"]["status"] == "stale"
    assert result["weather"]["observation"]["temperature_c"] == 27.2
    assert result["air_quality"]["status"] == "valid"
    assert result["air_quality"]["observation"]["metrics"]["us_aqi"]["value"] == 118


def test_source_intervals_remain_independent_and_scope_is_not_device_telemetry() -> None:
    context = ExternalEnvironmentAcquirer(
        settings(),
        weather_fetcher=weather_sample,
        air_quality_fetcher=air_quality_sample,
    )
    context.refresh_weather()
    context.refresh_air_quality()
    result = context.snapshot(now=NOW)
    assert settings().weather_refresh_seconds == 300
    assert settings().air_quality_refresh_seconds == 900
    assert result["weather"]["scope"] == "modeled_outdoor_facility_context"
    assert result["air_quality"]["scope"] == "modeled_outdoor_facility_context"
    assert "sensor_id" not in result["weather"]["observation"]
    assert "sensor_id" not in result["air_quality"]["observation"]


def test_weather_and_air_quality_poll_loops_use_separate_intervals() -> None:
    weather_fetch = Mock(return_value=weather_sample())
    air_fetch = Mock(return_value=air_quality_sample())
    context = ExternalEnvironmentAcquirer(
        settings(), weather_fetcher=weather_fetch, air_quality_fetcher=air_fetch
    )
    delays: list[float] = []

    async def stop_after_first_cycle(delay: float) -> None:
        delays.append(delay)
        raise asyncio.CancelledError

    with patch("app.services.environment_context.asyncio.sleep", stop_after_first_cycle):
        try:
            asyncio.run(context._poll_provider("weather"))
        except asyncio.CancelledError:
            pass
        try:
            asyncio.run(context._poll_provider("air_quality"))
        except asyncio.CancelledError:
            pass

    assert delays == [300, 900]
    weather_fetch.assert_called_once_with()
    air_fetch.assert_called_once_with()
