from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import BigInteger, cast, func, select
from sqlalchemy.orm import Session

from app.api.auth import AuthContext, get_auth_context
from app.db.session import get_db
from app.models import (
    AlertEvent,
    CleaningTask,
    Device,
    Facility,
    HygieneScore,
    Incident,
    SensorReading,
    TelemetryEvent,
    Washroom,
)

# FastAPI query and dependency declarations intentionally use endpoint defaults.
# ruff: noqa: B008
router = APIRouter(prefix="/api/v1/analytics", tags=["Analytics"])
INTERVAL_SECONDS = {"5m": 300, "1h": 3600, "1d": 86400}


def _problem(code: int, key: str, title: str, detail: str) -> HTTPException:
    return HTTPException(code, detail={"code": key, "title": title, "detail": detail})


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise _problem(
            422, "timezone_required", "Timezone required", "Time bounds must include an offset."
        )
    return value.astimezone(UTC)


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _scoped_washrooms(auth: AuthContext, facility_id: UUID | None, washroom_id: UUID | None):
    query = (
        select(Washroom.id)
        .join(Facility, Facility.id == Washroom.facility_id)
        .where(Facility.status == "active", Washroom.status == "active")
    )
    if auth.user.role != "super_admin":
        query = query.where(Facility.organization_id == auth.user.organization_id)
    if facility_id:
        query = query.where(Facility.id == facility_id)
    if washroom_id:
        query = query.where(Washroom.id == washroom_id)
    return query


def _analytics_data(
    db: Session,
    auth: AuthContext,
    *,
    from_time: datetime,
    to_time: datetime,
    interval: str,
    facility_id: UUID | None,
    washroom_id: UUID | None,
    source_mode: str | None,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    start, end = _utc(from_time), _utc(to_time)
    if start >= end or end - start > timedelta(days=31):
        raise _problem(
            422,
            "invalid_time_range",
            "Invalid time range",
            "Use a positive time range no longer than 31 days.",
        )
    seconds = INTERVAL_SECONDS.get(interval)
    if seconds is None:
        raise _problem(422, "invalid_interval", "Invalid interval", "Use 5m, 1h, or 1d.")
    if source_mode not in (None, "live_hardware", "simulation"):
        raise _problem(
            422, "invalid_source_mode", "Invalid source mode", "Use live_hardware or simulation."
        )
    if page < 1 or not 1 <= page_size <= 50_000:
        raise _problem(
            422,
            "invalid_pagination",
            "Invalid pagination",
            "Use page >= 1 and page_size from 1 to 50000.",
        )

    scoped = _scoped_washrooms(auth, facility_id, washroom_id)
    bucket = cast(
        func.floor(func.extract("epoch", SensorReading.observed_at) / seconds) * seconds, BigInteger
    )
    reading_query = (
        select(
            bucket.label("bucket"),
            Device.washroom_id,
            SensorReading.sensor_key,
            SensorReading.metric,
            SensorReading.unit,
            TelemetryEvent.source_mode,
            SensorReading.quality,
            func.avg(SensorReading.raw_value).label("value"),
            func.count(SensorReading.id).label("sample_count"),
        )
        .join(TelemetryEvent, TelemetryEvent.id == SensorReading.telemetry_event_id)
        .join(Device, Device.id == TelemetryEvent.device_id)
        .where(
            Device.washroom_id.in_(scoped),
            TelemetryEvent.validation_result == "accepted",
            TelemetryEvent.observed_at >= start,
            TelemetryEvent.observed_at < end,
        )
        .group_by(
            bucket,
            Device.washroom_id,
            SensorReading.sensor_key,
            SensorReading.metric,
            SensorReading.unit,
            TelemetryEvent.source_mode,
            SensorReading.quality,
        )
    )
    if source_mode:
        reading_query = reading_query.where(TelemetryEvent.source_mode == source_mode)

    score_bucket = cast(
        func.floor(func.extract("epoch", HygieneScore.calculated_at) / seconds) * seconds,
        BigInteger,
    )
    score_query = (
        select(
            score_bucket.label("bucket"),
            HygieneScore.washroom_id,
            HygieneScore.algorithm_version,
            HygieneScore.source_mode,
            HygieneScore.quality,
            func.avg(HygieneScore.value).label("value"),
            func.count(HygieneScore.id).label("sample_count"),
        )
        .where(
            HygieneScore.washroom_id.in_(scoped),
            HygieneScore.calculated_at >= start,
            HygieneScore.calculated_at < end,
        )
        .group_by(
            score_bucket,
            HygieneScore.washroom_id,
            HygieneScore.algorithm_version,
            HygieneScore.source_mode,
            HygieneScore.quality,
        )
    )
    if source_mode:
        score_query = score_query.where(HygieneScore.source_mode == source_mode)

    points: list[dict[str, Any]] = []
    for row in db.execute(reading_query):
        points.append(
            {
                "observed_at": datetime.fromtimestamp(int(row.bucket), UTC),
                "washroom_id": str(row.washroom_id),
                "metric": f"{row.sensor_key}.{row.metric}",
                "value": float(row.value) if row.value is not None else None,
                "unit": row.unit,
                "source_mode": row.source_mode,
                "quality": row.quality,
                "sample_count": int(row.sample_count),
            }
        )
    for row in db.execute(score_query):
        points.append(
            {
                "observed_at": datetime.fromtimestamp(int(row.bucket), UTC),
                "washroom_id": str(row.washroom_id),
                "metric": f"hygiene_score:{row.algorithm_version}",
                "value": float(row.value) if row.value is not None else None,
                "unit": "score/100",
                "source_mode": row.source_mode,
                "quality": row.quality,
                "sample_count": int(row.sample_count),
            }
        )
    points.sort(
        key=lambda point: (
            point["observed_at"],
            point["washroom_id"],
            point["metric"],
            point["source_mode"],
            point["quality"],
        )
    )

    incident_scope = select(Incident.id).where(
        Incident.washroom_id.in_(scoped), Incident.opened_at >= start, Incident.opened_at < end
    )
    incident_count = (
        db.scalar(select(func.count()).select_from(Incident).where(Incident.id.in_(incident_scope)))
        or 0
    )
    resolved_count = (
        db.scalar(
            select(func.count())
            .select_from(Incident)
            .where(
                Incident.washroom_id.in_(scoped),
                Incident.resolved_at >= start,
                Incident.resolved_at < end,
            )
        )
        or 0
    )
    completed_tasks = (
        db.scalar(
            select(func.count())
            .select_from(CleaningTask)
            .where(
                CleaningTask.washroom_id.in_(scoped),
                CleaningTask.completed_at >= start,
                CleaningTask.completed_at < end,
            )
        )
        or 0
    )
    reporting_query = (
        select(func.count(func.distinct(TelemetryEvent.device_id)))
        .select_from(TelemetryEvent)
        .join(Device, Device.id == TelemetryEvent.device_id)
        .where(
            Device.washroom_id.in_(scoped),
            TelemetryEvent.validation_result == "accepted",
            TelemetryEvent.observed_at >= start,
            TelemetryEvent.observed_at < end,
        )
    )
    if source_mode:
        reporting_query = reporting_query.where(TelemetryEvent.source_mode == source_mode)
    reporting_devices = db.scalar(reporting_query) or 0
    scoped_device_count = (
        db.scalar(
            select(func.count(Device.id)).where(
                Device.washroom_id.in_(scoped), Device.revoked_at.is_(None)
            )
        )
        or 0
    )
    response_rows = db.execute(
        select(Incident.opened_at, AlertEvent.occurred_at)
        .join(AlertEvent, AlertEvent.incident_id == Incident.id)
        .where(
            Incident.washroom_id.in_(scoped),
            AlertEvent.event_type == "acknowledged",
            AlertEvent.occurred_at >= start,
            AlertEvent.occurred_at < end,
        )
    ).all()
    response_seconds = [
        max(0.0, (_as_utc(acknowledged) - _as_utc(opened)).total_seconds())
        for opened, acknowledged in response_rows
    ]
    task_duration_rows = db.execute(
        select(CleaningTask.started_at, CleaningTask.created_at, CleaningTask.completed_at).where(
            CleaningTask.washroom_id.in_(scoped),
            CleaningTask.completed_at >= start,
            CleaningTask.completed_at < end,
        )
    ).all()
    task_seconds = [
        max(0.0, (_as_utc(completed) - _as_utc(started or created)).total_seconds())
        for started, created, completed in task_duration_rows
        if completed is not None
    ]

    observation_counts_query = (
        select(
            TelemetryEvent.source_mode,
            SensorReading.quality,
            func.count(SensorReading.id).label("record_count"),
        )
        .join(TelemetryEvent, TelemetryEvent.id == SensorReading.telemetry_event_id)
        .join(Device, Device.id == TelemetryEvent.device_id)
        .where(
            Device.washroom_id.in_(scoped),
            TelemetryEvent.validation_result == "accepted",
            TelemetryEvent.observed_at >= start,
            TelemetryEvent.observed_at < end,
        )
        .group_by(TelemetryEvent.source_mode, SensorReading.quality)
        .order_by(TelemetryEvent.source_mode, SensorReading.quality)
    )
    if source_mode:
        observation_counts_query = observation_counts_query.where(TelemetryEvent.source_mode == source_mode)
    observation_denominators = [
        {
            "source_mode": row.source_mode,
            "quality": row.quality,
            "record_count": int(row.record_count),
        }
        for row in db.execute(observation_counts_query)
    ]
    observation_record_count = sum(row["record_count"] for row in observation_denominators)
    telemetry_event_query = (
        select(func.count(TelemetryEvent.id))
        .select_from(TelemetryEvent)
        .join(Device, Device.id == TelemetryEvent.device_id)
        .where(
            Device.washroom_id.in_(scoped),
            TelemetryEvent.validation_result == "accepted",
            TelemetryEvent.observed_at >= start,
            TelemetryEvent.observed_at < end,
        )
    )
    events_with_readings_query = (
        select(func.count(func.distinct(TelemetryEvent.id)))
        .select_from(TelemetryEvent)
        .join(Device, Device.id == TelemetryEvent.device_id)
        .join(SensorReading, SensorReading.telemetry_event_id == TelemetryEvent.id)
        .where(
            Device.washroom_id.in_(scoped),
            TelemetryEvent.validation_result == "accepted",
            TelemetryEvent.observed_at >= start,
            TelemetryEvent.observed_at < end,
        )
    )
    if source_mode:
        telemetry_event_query = telemetry_event_query.where(TelemetryEvent.source_mode == source_mode)
        events_with_readings_query = events_with_readings_query.where(TelemetryEvent.source_mode == source_mode)
    telemetry_event_count = int(db.scalar(telemetry_event_query) or 0)
    events_with_readings = int(db.scalar(events_with_readings_query) or 0)

    total = len(points)
    offset = (page - 1) * page_size
    return {
        "from": start,
        "to": end,
        "interval": interval,
        "timezone": "UTC",
        "points": points[offset : offset + page_size],
        "page": page,
        "page_size": page_size,
        "total": total,
        "has_more": offset + page_size < total,
        "summary": {
            "incidents_opened": int(incident_count),
            "incidents_resolved": int(resolved_count),
            "cleaning_tasks_completed": int(completed_tasks),
            "devices_with_telemetry": int(reporting_devices),
            "devices_in_scope": int(scoped_device_count),
            "incident_acknowledgements": len(response_seconds),
            "average_incident_response_seconds": round(
                sum(response_seconds) / len(response_seconds), 1
            )
            if response_seconds
            else None,
            "completed_task_durations": len(task_seconds),
            "observation_records": observation_record_count,
            "observation_denominators": observation_denominators,
            "accepted_telemetry_events": telemetry_event_count,
            "events_with_observations": events_with_readings,
            "events_without_observations": max(0, telemetry_event_count - events_with_readings),
            "event_observation_coverage_percent": round(100 * events_with_readings / telemetry_event_count, 1)
            if telemetry_event_count
            else None,
            "average_cleaning_task_seconds": round(sum(task_seconds) / len(task_seconds), 1)
            if task_seconds
            else None,
            "device_reporting_coverage_percent": round(
                100 * reporting_devices / scoped_device_count, 1
            )
            if scoped_device_count
            else None,
        },
    }


@router.get("")
def analytics(
    from_time: datetime = Query(alias="from"),
    to_time: datetime = Query(alias="to"),
    interval: str = "1h",
    facility_id: UUID | None = None,
    washroom_id: UUID | None = None,
    source_mode: str | None = None,
    page: int = 1,
    page_size: int = 500,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _analytics_data(
        db,
        auth,
        from_time=from_time,
        to_time=to_time,
        interval=interval,
        facility_id=facility_id,
        washroom_id=washroom_id,
        source_mode=source_mode,
        page=page,
        page_size=page_size,
    )


@router.get("/export.csv")
def export_analytics_csv(
    from_time: datetime = Query(alias="from"),
    to_time: datetime = Query(alias="to"),
    interval: str = "1h",
    facility_id: UUID | None = None,
    washroom_id: UUID | None = None,
    source_mode: str | None = None,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    start, end = _utc(from_time), _utc(to_time)
    if end - start > timedelta(days=7):
        raise _problem(
            422,
            "export_range_too_large",
            "Export range too large",
            "CSV exports are limited to 7 days.",
        )
    data = _analytics_data(
        db,
        auth,
        from_time=start,
        to_time=end,
        interval=interval,
        facility_id=facility_id,
        washroom_id=washroom_id,
        source_mode=source_mode,
        page=1,
        page_size=50_000,
    )
    if data["has_more"]:
        raise _problem(
            422,
            "export_too_many_points",
            "Export too large",
            "Narrow the time range or use a larger aggregation interval.",
        )
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(
        [
            "observed_at_utc",
            "washroom_id",
            "metric",
            "value",
            "unit",
            "quality",
            "source_mode",
            "sample_count",
        ]
    )
    for point in data["points"]:
        writer.writerow(
            [
                point["observed_at"].isoformat().replace("+00:00", "Z"),
                point["washroom_id"],
                point["metric"],
                point["value"],
                point["unit"],
                point["quality"],
                point["source_mode"],
                point["sample_count"],
            ]
        )
    return StreamingResponse(
        iter([stream.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=iotsense-analytics.csv"},
    )
