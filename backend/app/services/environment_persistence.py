"""Idempotent tenant-scoped persistence for external facility context snapshots."""

from __future__ import annotations

import math
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models import Facility, FacilityEnvironmentObservation

UNIQUE_KEY = ("facility_id", "provider", "metric", "observed_at")
ALLOWED_PROVIDERS = {"open_meteo_weather", "open_meteo_air_quality"}


class EnvironmentFacilityScopeError(ValueError):
    """The facility does not belong to the supplied organization scope."""


def _aware_datetime(value: Any, field: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be a timezone-aware datetime")
    return value


def _row(
    *,
    facility_id: UUID,
    provider: str,
    metric: str,
    value: float | int | None,
    unit: str,
    quality: str,
    observed_at: datetime,
    retrieved_at: datetime,
    provider_interval_seconds: int,
    requested_latitude: float,
    requested_longitude: float,
    provider_grid_latitude: float,
    provider_grid_longitude: float,
) -> dict[str, Any]:
    if provider not in ALLOWED_PROVIDERS:
        raise ValueError("Unknown environment provider")
    if quality not in {"valid", "missing", "invalid", "stale"}:
        raise ValueError("Unknown environment observation quality")
    if quality in {"valid", "stale"} and value is None:
        raise ValueError("Valid or stale environment values require a numeric value")
    if quality in {"missing", "invalid"} and value is not None:
        raise ValueError("Missing or invalid environment values cannot contain a numeric value")
    if value is not None and (
        isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
    ):
        raise ValueError("Environment values must be finite numbers")
    if not metric or len(metric) > 64 or not unit or len(unit) > 32:
        raise ValueError("Environment metric and unit must be non-empty and bounded")
    if (
        isinstance(provider_interval_seconds, bool)
        or not isinstance(provider_interval_seconds, int)
        or not 1 <= provider_interval_seconds <= 86_400
    ):
        raise ValueError("Provider interval is out of range")
    coordinates = (
        (requested_latitude, -90, 90),
        (provider_grid_latitude, -90, 90),
        (requested_longitude, -180, 180),
        (provider_grid_longitude, -180, 180),
    )
    if any(
        not math.isfinite(coordinate) or not low <= coordinate <= high
        for coordinate, low, high in coordinates
    ):
        raise ValueError("Environment coordinates are out of range")
    return {
        "id": uuid4(),
        "facility_id": facility_id,
        "provider": provider,
        "scope": "modeled_outdoor_facility_context",
        "metric": metric,
        "value": Decimal(str(value)) if value is not None else None,
        "unit": unit,
        "quality": quality,
        "observed_at": _aware_datetime(observed_at, "observed_at"),
        "retrieved_at": _aware_datetime(retrieved_at, "retrieved_at"),
        "provider_interval_seconds": provider_interval_seconds,
        "requested_latitude": Decimal(str(requested_latitude)),
        "requested_longitude": Decimal(str(requested_longitude)),
        "provider_grid_latitude": Decimal(str(provider_grid_latitude)),
        "provider_grid_longitude": Decimal(str(provider_grid_longitude)),
    }


def _snapshot_rows(
    facility_id: UUID,
    provider_state: dict[str, Any],
) -> list[dict[str, Any]]:
    observation = provider_state.get("observation")
    if observation is None:
        return []
    provider = observation.get("source")
    common = {
        "facility_id": facility_id,
        "provider": provider,
        "observed_at": observation.get("observed_at"),
        "retrieved_at": observation.get("retrieved_at"),
        "provider_interval_seconds": observation.get("provider_interval_seconds"),
        "requested_latitude": observation.get("requested_latitude"),
        "requested_longitude": observation.get("requested_longitude"),
        "provider_grid_latitude": observation.get("provider_grid_latitude"),
        "provider_grid_longitude": observation.get("provider_grid_longitude"),
    }
    freshness = provider_state.get("status")
    if freshness not in {"valid", "stale", "error"}:
        raise ValueError("Provider state cannot be persisted without a successful observation")

    if provider == "open_meteo_weather":
        weather_fields = {
            "temperature_2m": ("temperature_c", "°C"),
            "relative_humidity_2m": ("relative_humidity_percent", "%"),
            "surface_pressure": ("surface_pressure_hpa", "hPa"),
        }
        result = []
        for metric, (field, unit) in weather_fields.items():
            value = observation.get(field)
            result.append(
                _row(
                    **common,
                    metric=metric,
                    value=value,
                    unit=unit,
                    quality="stale" if freshness == "stale" else "valid",
                )
            )
        return result

    if provider != "open_meteo_air_quality":
        raise ValueError("Unknown environment provider")
    metrics = observation.get("metrics")
    if not isinstance(metrics, dict):
        raise ValueError("Air-quality observation metrics are invalid")
    result = []
    for metric, details in metrics.items():
        if not isinstance(details, dict):
            raise ValueError("Air-quality metric details are invalid")
        quality = details.get("quality")
        if freshness == "stale" and quality == "valid":
            quality = "stale"
        result.append(
            _row(
                **common,
                metric=metric,
                value=details.get("value"),
                unit=details.get("unit"),
                quality=quality,
            )
        )
    return result


def persist_environment_snapshot(
    db: Session,
    *,
    organization_id: UUID,
    facility_id: UUID,
    snapshot: dict[str, Any],
) -> int:
    """Insert a unified external snapshot idempotently for an explicit tenant facility.

    This function does not commit. The caller owns the transaction. Duplicate
    provider/metric/observation-time rows are ignored so poll retries are safe.
    """
    facility = db.scalar(
        select(Facility.id).where(
            Facility.id == facility_id,
            Facility.organization_id == organization_id,
        )
    )
    if facility is None:
        raise EnvironmentFacilityScopeError("Facility is outside the organization scope")

    rows = []
    for provider_name in ("weather", "air_quality"):
        provider_state = snapshot.get(provider_name)
        if provider_state is None:
            continue
        if not isinstance(provider_state, dict):
            raise ValueError("Environment provider state is invalid")
        rows.extend(_snapshot_rows(facility_id, provider_state))
    if not rows:
        return 0

    dialect_name = db.get_bind().dialect.name
    if dialect_name == "postgresql":
        insert = postgresql_insert(FacilityEnvironmentObservation)
    elif dialect_name == "sqlite":
        insert = sqlite_insert(FacilityEnvironmentObservation)
    else:
        raise RuntimeError("Environment persistence requires PostgreSQL or SQLite")
    statement = insert.values(rows).on_conflict_do_nothing(index_elements=list(UNIQUE_KEY))
    return int(db.execute(statement).rowcount or 0)


def persist_for_configured_facility(
    db: Session,
    *,
    facility_id: UUID,
    snapshot: dict[str, Any],
) -> int:
    """Resolve the configured facility's organization and persist within that scope."""
    facility = db.get(Facility, facility_id)
    if facility is None:
        raise EnvironmentFacilityScopeError("Configured environment facility does not exist")
    return persist_environment_snapshot(
        db,
        organization_id=facility.organization_id,
        facility_id=facility.id,
        snapshot=snapshot,
    )
