"""Unified, in-memory contract and independent polling for external context."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from threading import RLock
from typing import Any, Literal

from app.core.config import Settings
from app.services.air_quality_client import (
    AirQualityObservation,
    fetch_air_quality,
)
from app.services.weather_client import WeatherObservation, fetch_weather

logger = logging.getLogger("iotsense.environment_context")
ProviderStatus = Literal["valid", "stale", "missing", "error"]


@dataclass(frozen=True)
class _ProviderCache:
    observation: WeatherObservation | AirQualityObservation | None = None
    last_attempt_at: datetime | None = None
    last_success_at: datetime | None = None
    error_code: str | None = None


def _now_utc() -> datetime:
    return datetime.now(UTC)


class ExternalEnvironmentAcquirer:
    """Poll weather and air quality independently while retaining source provenance."""

    def __init__(
        self,
        settings: Settings,
        *,
        weather_fetcher: Callable[[], WeatherObservation] | None = None,
        air_quality_fetcher: Callable[[], AirQualityObservation] | None = None,
        snapshot_sink: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.settings = settings
        self.weather_fetcher = weather_fetcher or (
            lambda: fetch_weather(
                settings.facility_latitude,
                settings.facility_longitude,
                timeout_seconds=settings.weather_request_timeout_seconds,
            )
        )
        self.air_quality_fetcher = air_quality_fetcher or (
            lambda: fetch_air_quality(
                settings.facility_latitude,
                settings.facility_longitude,
                timeout_seconds=settings.weather_request_timeout_seconds,
            )
        )
        self.snapshot_sink = snapshot_sink
        self._lock = RLock()
        self._weather = _ProviderCache()
        self._air_quality = _ProviderCache()
        self._persistence_status = "disabled" if snapshot_sink is None else "ready"
        self._last_persisted_at: datetime | None = None

    def _refresh(self, provider: str) -> None:
        if provider == "weather":
            fetch = self.weather_fetcher
        elif provider == "air_quality":
            fetch = self.air_quality_fetcher
        else:
            raise ValueError("Unknown provider")

        attempted_at = _now_utc()
        try:
            observation = fetch()
        except Exception as exc:
            logger.warning(
                "environment_provider_refresh_failed",
                extra={"provider": provider, "error_type": type(exc).__name__},
            )
            with self._lock:
                previous = self._weather if provider == "weather" else self._air_quality
                updated = _ProviderCache(
                    observation=previous.observation,
                    last_attempt_at=attempted_at,
                    last_success_at=previous.last_success_at,
                    error_code="provider_unavailable",
                )
                if provider == "weather":
                    self._weather = updated
                else:
                    self._air_quality = updated
            return

        with self._lock:
            updated = _ProviderCache(
                observation=observation,
                last_attempt_at=attempted_at,
                last_success_at=attempted_at,
                error_code=None,
            )
            if provider == "weather":
                self._weather = updated
            else:
                self._air_quality = updated
        if self.snapshot_sink is not None:
            try:
                self.snapshot_sink(self.snapshot())
            except Exception as exc:
                logger.warning(
                    "environment_context_persistence_failed",
                    extra={"error_type": type(exc).__name__},
                )
                with self._lock:
                    self._persistence_status = "error"
            else:
                with self._lock:
                    self._persistence_status = "success"
                    self._last_persisted_at = _now_utc()

    def refresh_weather(self) -> None:
        self._refresh("weather")

    def refresh_air_quality(self) -> None:
        self._refresh("air_quality")

    @staticmethod
    def _provider_view(
        cache: _ProviderCache,
        *,
        refresh_seconds: int,
        now: datetime,
    ) -> dict[str, Any]:
        observation = cache.observation
        if observation is None:
            status: ProviderStatus = "error" if cache.error_code else "missing"
        else:
            age_seconds = (now - observation.observed_at).total_seconds()
            stale_after = max(refresh_seconds, observation.provider_interval_seconds * 2, 900)
            if age_seconds < 0 or age_seconds > stale_after:
                status = "stale"
            elif cache.error_code:
                status = "error"
            else:
                status = "valid"

        return {
            "status": status,
            "source": observation.source if observation else None,
            "scope": observation.scope if observation else "modeled_outdoor_facility_context",
            "observation": asdict(observation) if observation else None,
            "last_attempt_at": cache.last_attempt_at,
            "last_success_at": cache.last_success_at,
            "error_code": cache.error_code,
        }

    def snapshot(self, *, now: datetime | None = None) -> dict[str, Any]:
        """Return independently sourced provider states without mixing sensor channels."""
        generated_at = now or _now_utc()
        if generated_at.tzinfo is None:
            raise ValueError("snapshot time must be timezone-aware")
        generated_at = generated_at.astimezone(UTC)
        with self._lock:
            weather = self._weather
            air_quality = self._air_quality
            persistence_status = self._persistence_status
            last_persisted_at = self._last_persisted_at
        return {
            "contract_version": "environment-context-v1",
            "generated_at": generated_at,
            "weather": self._provider_view(
                weather,
                refresh_seconds=self.settings.weather_refresh_seconds,
                now=generated_at,
            ),
            "air_quality": self._provider_view(
                air_quality,
                refresh_seconds=self.settings.air_quality_refresh_seconds,
                now=generated_at,
            ),
            "persistence": {
                "status": persistence_status,
                "last_persisted_at": last_persisted_at,
            },
        }

    async def _poll_provider(self, provider: Literal["weather", "air_quality"]) -> None:
        interval = (
            self.settings.weather_refresh_seconds
            if provider == "weather"
            else self.settings.air_quality_refresh_seconds
        )
        refresh = self.refresh_weather if provider == "weather" else self.refresh_air_quality
        while True:
            await asyncio.to_thread(refresh)
            await asyncio.sleep(interval)

    async def run(self) -> None:
        """Run independent schedules. Cancellation propagates during application shutdown."""
        await asyncio.gather(self._poll_provider("weather"), self._poll_provider("air_quality"))
