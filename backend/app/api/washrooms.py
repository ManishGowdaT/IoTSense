from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.auth import AuthContext, get_auth_context
from app.core.config import get_settings
from app.db.session import get_db
from app.models import (
    Device,
    Facility,
    FacilityEnvironmentObservation,
    HygieneScore,
    ScoreInput,
    Sensor,
    SensorReading,
    TelemetryEvent,
    Washroom,
)
from app.services.cause_identification import (
    CauseObservation,
    ContextObservation,
    identify_causes,
)

router = APIRouter(prefix="/api/v1/washrooms", tags=["Washrooms"])


def _number(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def is_current(timestamp: datetime, now: datetime) -> bool:
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=UTC)
    return 0 <= (now - timestamp).total_seconds() <= get_settings().hygiene_score_stale_after_seconds


def live_washrooms(db: Session, auth: AuthContext, facility_id: UUID | None = None) -> dict[str, Any]:
    """Return current persisted device state, restricted to the signed-in organization."""
    query = (
        select(Washroom, Facility)
        .join(Facility, Facility.id == Washroom.facility_id)
        .where(Washroom.status == "active", Facility.status == "active")
    )
    if auth.user.role != "super_admin":
        if auth.user.organization_id is None:
            return {"items": [], "generated_at": datetime.now(UTC)}
        query = query.where(Facility.organization_id == auth.user.organization_id)
    if facility_id is not None:
        query = query.where(Facility.id == facility_id)

    rooms = db.execute(query.order_by(Facility.name, Washroom.name)).all()
    items: list[dict[str, Any]] = []
    for room, facility in rooms:
        devices = list(db.scalars(select(Device).where(Device.washroom_id == room.id)))
        device_items: list[dict[str, Any]] = []
        latest_event: TelemetryEvent | None = None
        latest_device: Device | None = None
        for device in devices:
            event = db.scalar(
                select(TelemetryEvent)
                .where(
                    TelemetryEvent.device_id == device.id,
                    TelemetryEvent.source_mode == "live_hardware",
                    TelemetryEvent.validation_result == "accepted",
                )
                .order_by(TelemetryEvent.sequence.desc())
                .limit(1)
            )
            device_items.append({
                "id": str(device.id),
                "name": device.name,
                "status": device.status,
                "last_seen_at": device.last_seen_at,
                "firmware_version": device.firmware_version,
                "sensors": [
                    {"sensor_key": sensor.sensor_key, "status": sensor.status, "model": sensor.model}
                    for sensor in db.scalars(
                        select(Sensor).where(Sensor.device_id == device.id).order_by(Sensor.sensor_key)
                    )
                ],
            })
            if event is not None and (latest_event is None or event.received_at > latest_event.received_at):
                latest_event, latest_device = event, device

        latest = None
        cause_inputs: list[CauseObservation] = []
        if latest_event is not None:
            readings = db.scalars(
                select(SensorReading)
                .where(SensorReading.telemetry_event_id == latest_event.id)
                .order_by(SensorReading.sensor_key, SensorReading.metric)
            )
            latest = {
                "event_id": str(latest_event.id),
                "device_id": str(latest_device.id) if latest_device else None,
                "sequence": latest_event.sequence,
                "observed_at": latest_event.observed_at,
                "received_at": latest_event.received_at,
                "source_mode": latest_event.source_mode,
                "firmware_version": latest_event.firmware_version,
                "readings": [
                    {
                        "sensor_key": item.sensor_key,
                        "metric": item.metric,
                        "value": _number(item.raw_value),
                        "unit": item.unit,
                        "quality": item.quality,
                        "metadata": item.metadata_json,
                    }
                    for item in readings
                ],
            }

            cause_rows = db.execute(
                select(SensorReading, Sensor)
                .outerjoin(Sensor, Sensor.id == SensorReading.sensor_id)
                .where(SensorReading.telemetry_event_id == latest_event.id)
                .order_by(SensorReading.sensor_key, SensorReading.metric)
            ).all()
            cause_inputs = [
                CauseObservation(
                    id=reading.id,
                    sensor_key=reading.sensor_key,
                    metric=reading.metric,
                    value=_number(reading.raw_value),
                    unit=reading.unit,
                    quality=reading.quality,
                    observed_at=(
                        reading.observed_at.replace(tzinfo=UTC)
                        if reading.observed_at.tzinfo is None
                        else reading.observed_at
                    ),
                    calibration_metadata=(
                        sensor.calibration_metadata
                        if sensor is not None and isinstance(sensor.calibration_metadata, dict)
                        else {}
                    ),
                )
                for reading, sensor in cause_rows
            ]
        latest_context_times = (
            select(
                FacilityEnvironmentObservation.provider,
                FacilityEnvironmentObservation.metric,
                func.max(FacilityEnvironmentObservation.observed_at).label("observed_at"),
            )
            .where(FacilityEnvironmentObservation.facility_id == facility.id)
            .group_by(
                FacilityEnvironmentObservation.provider,
                FacilityEnvironmentObservation.metric,
            )
            .subquery()
        )
        context_query = select(FacilityEnvironmentObservation).join(
            latest_context_times,
            (FacilityEnvironmentObservation.provider == latest_context_times.c.provider)
            & (FacilityEnvironmentObservation.metric == latest_context_times.c.metric)
            & (FacilityEnvironmentObservation.observed_at == latest_context_times.c.observed_at),
        ).where(FacilityEnvironmentObservation.facility_id == facility.id)
        latest_context_rows = db.scalars(context_query).all()
        cause_context = [
            ContextObservation(
                id=row.id,
                provider=row.provider,
                scope=row.scope,
                metric=row.metric,
                value=_number(row.value),
                unit=row.unit,
                quality=row.quality,
                observed_at=(
                    row.observed_at.replace(tzinfo=UTC)
                    if row.observed_at.tzinfo is None
                    else row.observed_at
                ),
                provider_interval_seconds=row.provider_interval_seconds,
            )
            for row in latest_context_rows
        ]
        cause_indicators = identify_causes(
            physical_observations=cause_inputs,
            external_context=cause_context,
        )

        score = db.scalar(
            select(HygieneScore)
            .where(HygieneScore.washroom_id == room.id, HygieneScore.source_mode == "live_hardware")
            .order_by(HygieneScore.calculated_at.desc())
            .limit(1)
        )
        now = datetime.now(UTC)
        if latest and not is_current(latest["observed_at"], now):
            for reading in latest["readings"]:
                if reading["quality"] in ("valid", "uncalibrated"):
                    reading["quality"] = "stale"
        if score and (not latest or not is_current(latest["observed_at"], now)
                      or not is_current(score.calculated_at, now)):
            score = None
        channel_contributions: list[dict[str, Any]] = []
        if score is not None:
            contribution_rows = db.execute(
                select(
                    SensorReading.sensor_key,
                    SensorReading.metric,
                    SensorReading.unit,
                    func.sum(ScoreInput.contribution),
                    func.sum(ScoreInput.weight),
                    func.count(ScoreInput.id),
                )
                .join(ScoreInput, ScoreInput.sensor_reading_id == SensorReading.id)
                .where(
                    ScoreInput.hygiene_score_id == score.id,
                    ScoreInput.contribution.is_not(None),
                    ScoreInput.weight.is_not(None),
                )
                .group_by(SensorReading.sensor_key, SensorReading.metric, SensorReading.unit)
                .order_by(SensorReading.sensor_key, SensorReading.metric)
            ).all()
            channel_contributions = [
                {
                    "sensor_key": sensor_key,
                    "metric": metric,
                    "unit": unit,
                    "weight": float(weight),
                    "weighted_contamination_points": float(contribution),
                    "normalized_risk": float(contribution / weight),
                    "sample_count": sample_count,
                }
                for (
                    sensor_key,
                    metric,
                    unit,
                    contribution,
                    weight,
                    sample_count,
                ) in contribution_rows
                if contribution is not None and weight is not None and weight != 0
            ]
        items.append({
            "washroom_id": str(room.id),
            "name": room.name,
            "location_label": room.location_label,
            "facility": {"id": str(facility.id), "name": facility.name},
            "devices": device_items,
            "latest": latest,
            "cause_indicators": cause_indicators,
            "hygiene_score": None if score is None else {
                "value": score.value,
                "classification": score.classification,
                "algorithm_version": score.algorithm_version,
                "quality": score.quality,
                "source_mode": score.source_mode,
                "calculated_at": score.calculated_at,
                "explanation": score.explanation,
                "channel_contributions": channel_contributions,
            },
        })
    return {"items": items, "generated_at": datetime.now(UTC)}


@router.get("/live")
def get_live_washrooms(
    facility_id: UUID | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return live_washrooms(db, auth, facility_id)


@router.get("/{washroomId}/history")
def get_washroom_history(
    washroom_id: UUID = Path(alias="washroomId"),
    from_time: datetime = Query(alias="from"),
    to_time: datetime = Query(alias="to"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    source_mode: str = "live_hardware",
) -> dict[str, Any]:
    if from_time.tzinfo is None or from_time.utcoffset() is None or to_time.tzinfo is None or to_time.utcoffset() is None:
        raise HTTPException(status_code=422, detail="from and to must include a timezone.")
    if from_time >= to_time or to_time - from_time > timedelta(days=31):
        raise HTTPException(status_code=422, detail="Use a valid range no longer than 31 days.")
    if source_mode not in {"live_hardware", "simulation", "all"}:
        raise HTTPException(status_code=422, detail="Use live_hardware, simulation, or all for source_mode.")

    scoped_room = select(Washroom.id).join(Facility, Facility.id == Washroom.facility_id).where(
        Washroom.id == washroom_id,
        Washroom.status == "active",
        Facility.status == "active",
    )
    if auth.user.role != "super_admin":
        scoped_room = scoped_room.where(Facility.organization_id == auth.user.organization_id)
    if db.scalar(scoped_room) is None:
        raise HTTPException(status_code=404, detail="Washroom not found.")

    base = (
        select(SensorReading, TelemetryEvent)
        .join(TelemetryEvent, TelemetryEvent.id == SensorReading.telemetry_event_id)
        .join(Device, Device.id == TelemetryEvent.device_id)
        .where(
            Device.washroom_id == washroom_id,
            TelemetryEvent.validation_result == "accepted",
            TelemetryEvent.observed_at >= from_time,
            TelemetryEvent.observed_at < to_time,
        )
    )
    if source_mode != "all":
        base = base.where(TelemetryEvent.source_mode == source_mode)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.execute(
        base.order_by(
            TelemetryEvent.observed_at.desc(),
            TelemetryEvent.sequence.desc(),
            SensorReading.sensor_key,
            SensorReading.metric,
            SensorReading.id,
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    denominator_query = (
        select(
            TelemetryEvent.source_mode,
            SensorReading.quality,
            func.count(SensorReading.id).label("record_count"),
        )
        .join(TelemetryEvent, TelemetryEvent.id == SensorReading.telemetry_event_id)
        .join(Device, Device.id == TelemetryEvent.device_id)
        .where(
            Device.washroom_id == washroom_id,
            TelemetryEvent.validation_result == "accepted",
            TelemetryEvent.observed_at >= from_time,
            TelemetryEvent.observed_at < to_time,
        )
        .group_by(TelemetryEvent.source_mode, SensorReading.quality)
        .order_by(TelemetryEvent.source_mode, SensorReading.quality)
    )
    if source_mode != "all":
        denominator_query = denominator_query.where(TelemetryEvent.source_mode == source_mode)
    denominators = [
        {"source_mode": row.source_mode, "quality": row.quality, "record_count": int(row.record_count)}
        for row in db.execute(denominator_query)
    ]
    event_query = select(func.count(TelemetryEvent.id)).select_from(TelemetryEvent).join(
        Device, Device.id == TelemetryEvent.device_id
    ).where(
        Device.washroom_id == washroom_id,
        TelemetryEvent.validation_result == "accepted",
        TelemetryEvent.observed_at >= from_time,
        TelemetryEvent.observed_at < to_time,
    )
    if source_mode != "all":
        event_query = event_query.where(TelemetryEvent.source_mode == source_mode)
    accepted_events = int(db.scalar(event_query) or 0)
    events_with_readings = int(
        db.scalar(
            select(func.count(func.distinct(TelemetryEvent.id)))
            .select_from(TelemetryEvent)
            .join(Device, Device.id == TelemetryEvent.device_id)
            .join(SensorReading, SensorReading.telemetry_event_id == TelemetryEvent.id)
            .where(
                Device.washroom_id == washroom_id,
                TelemetryEvent.validation_result == "accepted",
                TelemetryEvent.observed_at >= from_time,
                TelemetryEvent.observed_at < to_time,
                *([TelemetryEvent.source_mode == source_mode] if source_mode != "all" else []),
            )
        )
        or 0
    )
    return {
        "items": [
            {
                "reading_id": str(reading.id),
                "event_id": str(event.id),
                "sequence": event.sequence,
                "source_mode": event.source_mode,
                "firmware_version": event.firmware_version,
                "observed_at": reading.observed_at,
                "received_at": reading.received_at,
                "sensor_key": reading.sensor_key,
                "metric": reading.metric,
                "value": _number(reading.raw_value),
                "unit": reading.unit,
                "quality": reading.quality,
                "metadata": reading.metadata_json,
            }
            for reading, event in rows
        ],
        "page": page,
        "page_size": page_size,
        "total": total,
        "has_more": page * page_size < total,
        "denominators": denominators,
        "accepted_telemetry_events": accepted_events,
        "events_with_observations": events_with_readings,
        "events_without_observations": max(0, accepted_events - events_with_readings),
        "event_observation_coverage_percent": round(100 * events_with_readings / accepted_events, 1)
        if accepted_events
        else None,
    }
