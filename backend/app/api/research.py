from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.auth import AuthContext, get_auth_context, require_csrf
from app.db.session import get_db
from app.models import (
    AuditLog,
    CleaningConfirmation,
    Device,
    Facility,
    HygieneScore,
    ResearchInspection,
    SensorReading,
    TelemetryEvent,
    Washroom,
)

router = APIRouter(prefix="/api/v1/research", tags=["Research"])
MAX_EXPORT_ROWS = 50_000
CSV_FIELDS = [
    "record_type",
    "record_id",
    "washroom_id",
    "observed_at_utc",
    "source_mode",
    "quality",
    "sensor_key",
    "metric",
    "value",
    "unit",
    "algorithm_version",
    "classification",
    "protocol_version",
    "inspection_label",
    "blinding_status",
]


def _problem(code: int, detail: str) -> HTTPException:
    return HTTPException(status_code=code, detail=detail)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise _problem(422, "All time bounds must include a timezone offset.")
    return value.astimezone(UTC)


def _stored_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _scoped_washrooms(auth: AuthContext, facility_id: UUID | None, washroom_id: UUID | None):
    query = (
        select(Washroom.id)
        .join(Facility, Facility.id == Washroom.facility_id)
        .where(Washroom.status == "active", Facility.status == "active")
    )
    if auth.user.role != "super_admin":
        query = query.where(Facility.organization_id == auth.user.organization_id)
    if facility_id:
        query = query.where(Facility.id == facility_id)
    if washroom_id:
        query = query.where(Washroom.id == washroom_id)
    return query


class ResearchInspectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    washroom_id: UUID
    inspected_at: datetime
    protocol_version: str = Field(min_length=1, max_length=64)
    condition_label: str = Field(pattern="^(clean|moderate|dirty)$")
    blinding_status: str = Field(pattern="^(blinded|unblinded|unknown)$")
    note: str | None = Field(default=None, max_length=2000)
    evidence_reference: str | None = Field(default=None, max_length=500)

    @field_validator("inspected_at")
    @classmethod
    def inspection_time_has_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("inspected_at must include a timezone.")
        return value.astimezone(UTC)

    @field_validator("protocol_version")
    @classmethod
    def protocol_is_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A protocol version is required.")
        return value


def _inspection_data(row: ResearchInspection) -> dict:
    return {
        "id": row.id,
        "washroom_id": row.washroom_id,
        "inspected_at": row.inspected_at,
        "protocol_version": row.protocol_version,
        "condition_label": row.condition_label,
        "blinding_status": row.blinding_status,
        "note": row.note,
        "evidence_reference": row.evidence_reference,
    }


@router.post("/inspections", status_code=status.HTTP_201_CREATED)
def create_inspection(
    payload: ResearchInspectionRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    if auth.user.role not in {"facility_admin", "super_admin"}:
        raise _problem(403, "Only an authorized facility reviewer may record research inspections.")
    scoped = _scoped_washrooms(auth, None, payload.washroom_id)
    org_id = db.scalar(
        select(Facility.organization_id)
        .join(Washroom, Washroom.facility_id == Facility.id)
        .where(Washroom.id.in_(scoped))
    )
    if org_id is None:
        raise _problem(404, "Washroom not found.")
    row = ResearchInspection(
        id=uuid4(),
        washroom_id=payload.washroom_id,
        inspector_user_id=auth.user.id,
        inspected_at=payload.inspected_at,
        protocol_version=payload.protocol_version,
        condition_label=payload.condition_label,
        blinding_status=payload.blinding_status,
        note=payload.note.strip() if payload.note else None,
        evidence_reference=payload.evidence_reference,
    )
    db.add(row)
    db.add(
        AuditLog(
            id=uuid4(),
            organization_id=org_id,
            actor_user_id=auth.user.id,
            action="research.inspection.create",
            resource_type="research_inspection",
            resource_id=str(row.id),
            outcome="success",
            metadata_json={
                "washroom_id": str(row.washroom_id),
                "protocol_version": row.protocol_version,
                "condition_label": row.condition_label,
                "blinding_status": row.blinding_status,
            },
        )
    )
    db.commit()
    db.refresh(row)
    return _inspection_data(row)


@router.get("/inspections")
def list_inspections(
    from_time: Annotated[datetime | None, Query(alias="from")] = None,
    to_time: Annotated[datetime | None, Query(alias="to")] = None,
    facility_id: UUID | None = None,
    washroom_id: UUID | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 100,
    auth: Annotated[AuthContext, Depends(get_auth_context)] = None,
    db: Annotated[Session, Depends(get_db)] = None,
) -> dict:
    if (from_time is None) != (to_time is None):
        raise _problem(422, "Provide both from and to time bounds.")
    query = select(ResearchInspection).where(
        ResearchInspection.washroom_id.in_(_scoped_washrooms(auth, facility_id, washroom_id))
    )
    if from_time is not None and to_time is not None:
        start, end = _utc(from_time), _utc(to_time)
        if start >= end or end - start > timedelta(days=366):
            raise _problem(422, "Use a positive inspection time range no longer than 366 days.")
        query = query.where(
            ResearchInspection.inspected_at >= start, ResearchInspection.inspected_at < end
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(ResearchInspection.inspected_at.desc(), ResearchInspection.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return {
        "items": [_inspection_data(row) for row in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
        "has_more": page * page_size < total,
    }


@router.get("/export.zip")
def export_research_bundle(
    from_time: Annotated[datetime, Query(alias="from")],
    to_time: Annotated[datetime, Query(alias="to")],
    facility_id: UUID | None = None,
    washroom_id: UUID | None = None,
    include_simulation: bool = False,
    auth: Annotated[AuthContext, Depends(get_auth_context)] = None,
    db: Annotated[Session, Depends(get_db)] = None,
) -> Response:
    start, end = _utc(from_time), _utc(to_time)
    if start >= end or end - start > timedelta(days=31):
        raise _problem(422, "Use a positive research export range no longer than 31 days.")
    scoped = _scoped_washrooms(auth, facility_id, washroom_id)
    if washroom_id is not None and db.scalar(scoped) is None:
        raise _problem(404, "Washroom not found.")
    sources = ("live_hardware", "simulation") if include_simulation else ("live_hardware",)
    count_queries = [
        select(func.count(SensorReading.id))
        .join(TelemetryEvent, TelemetryEvent.id == SensorReading.telemetry_event_id)
        .join(Device, Device.id == TelemetryEvent.device_id)
        .where(
            Device.washroom_id.in_(scoped),
            TelemetryEvent.validation_result == "accepted",
            TelemetryEvent.source_mode.in_(sources),
            TelemetryEvent.observed_at >= start,
            TelemetryEvent.observed_at < end,
        ),
        select(func.count(HygieneScore.id)).where(
            HygieneScore.washroom_id.in_(scoped),
            HygieneScore.source_mode.in_(sources),
            HygieneScore.calculated_at >= start,
            HygieneScore.calculated_at < end,
        ),
        select(func.count(ResearchInspection.id)).where(
            ResearchInspection.washroom_id.in_(scoped),
            ResearchInspection.inspected_at >= start,
            ResearchInspection.inspected_at < end,
        ),
        select(func.count(CleaningConfirmation.id)).where(
            CleaningConfirmation.washroom_id.in_(scoped),
            CleaningConfirmation.confirmed_at >= start,
            CleaningConfirmation.confirmed_at < end,
        ),
    ]
    row_counts = [int(db.scalar(statement) or 0) for statement in count_queries]
    total = sum(row_counts)
    if total > MAX_EXPORT_ROWS:
        raise _problem(
            422,
            f"Research export contains {total} rows; maximum is {MAX_EXPORT_ROWS}. "
            "Narrow the date or site scope.",
        )

    records: list[dict[str, str]] = []
    readings = db.execute(
        select(SensorReading, TelemetryEvent, Device.washroom_id)
        .join(TelemetryEvent, TelemetryEvent.id == SensorReading.telemetry_event_id)
        .join(Device, Device.id == TelemetryEvent.device_id)
        .where(
            Device.washroom_id.in_(scoped),
            TelemetryEvent.validation_result == "accepted",
            TelemetryEvent.source_mode.in_(sources),
            TelemetryEvent.observed_at >= start,
            TelemetryEvent.observed_at < end,
        )
        .order_by(
            TelemetryEvent.observed_at,
            Device.washroom_id,
            SensorReading.sensor_key,
            SensorReading.metric,
            SensorReading.id,
        )
    )
    for reading, event, room_id in readings:
        records.append(
            {
                "record_type": "sensor_reading",
                "record_id": str(reading.id),
                "washroom_id": str(room_id),
                "observed_at_utc": _stored_utc(reading.observed_at)
                .isoformat()
                .replace("+00:00", "Z"),
                "source_mode": event.source_mode,
                "quality": reading.quality,
                "sensor_key": reading.sensor_key,
                "metric": reading.metric,
                "value": "" if reading.raw_value is None else str(reading.raw_value),
                "unit": reading.unit,
            }
        )
    scores = db.scalars(
        select(HygieneScore)
        .where(
            HygieneScore.washroom_id.in_(scoped),
            HygieneScore.source_mode.in_(sources),
            HygieneScore.calculated_at >= start,
            HygieneScore.calculated_at < end,
        )
        .order_by(HygieneScore.calculated_at, HygieneScore.washroom_id, HygieneScore.id)
    )
    for score in scores:
        records.append(
            {
                "record_type": "hygiene_score",
                "record_id": str(score.id),
                "washroom_id": str(score.washroom_id),
                "observed_at_utc": _stored_utc(score.calculated_at)
                .isoformat()
                .replace("+00:00", "Z"),
                "source_mode": score.source_mode,
                "quality": score.quality,
                "metric": "hygiene_score",
                "value": "" if score.value is None else str(score.value),
                "unit": "score/100",
                "algorithm_version": score.algorithm_version,
                "classification": score.classification,
            }
        )
    inspections = db.scalars(
        select(ResearchInspection)
        .where(
            ResearchInspection.washroom_id.in_(scoped),
            ResearchInspection.inspected_at >= start,
            ResearchInspection.inspected_at < end,
        )
        .order_by(
            ResearchInspection.inspected_at, ResearchInspection.washroom_id, ResearchInspection.id
        )
    )
    for inspection in inspections:
        records.append(
            {
                "record_type": "research_inspection",
                "record_id": str(inspection.id),
                "washroom_id": str(inspection.washroom_id),
                "observed_at_utc": _stored_utc(inspection.inspected_at)
                .isoformat()
                .replace("+00:00", "Z"),
                "source_mode": "independent_human_inspection",
                "quality": "human_labeled",
                "protocol_version": inspection.protocol_version,
                "inspection_label": inspection.condition_label,
                "blinding_status": inspection.blinding_status,
            }
        )
    confirmations = db.scalars(
        select(CleaningConfirmation)
        .where(
            CleaningConfirmation.washroom_id.in_(scoped),
            CleaningConfirmation.confirmed_at >= start,
            CleaningConfirmation.confirmed_at < end,
        )
        .order_by(
            CleaningConfirmation.confirmed_at,
            CleaningConfirmation.washroom_id,
            CleaningConfirmation.id,
        )
    )
    for confirmation in confirmations:
        records.append(
            {
                "record_type": "cleaning_confirmation",
                "record_id": str(confirmation.id),
                "washroom_id": str(confirmation.washroom_id),
                "observed_at_utc": _stored_utc(confirmation.confirmed_at)
                .isoformat()
                .replace("+00:00", "Z"),
                "source_mode": "independent_operational_inspection",
                "quality": "human_labeled",
                "inspection_label": confirmation.outcome,
            }
        )

    records.sort(key=lambda row: (row["observed_at_utc"], row["record_type"], row["record_id"]))
    text = io.StringIO(newline="")
    writer = csv.DictWriter(text, fieldnames=CSV_FIELDS, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    csv_bytes = text.getvalue().encode("utf-8")
    digest = hashlib.sha256(csv_bytes).hexdigest()
    counts: dict[str, int] = {}
    for row in records:
        counts[row["record_type"]] = counts.get(row["record_type"], 0) + 1
    manifest = {
        "manifest_version": "iotsense-research-export-v1",
        "from_utc": start.isoformat().replace("+00:00", "Z"),
        "to_utc_exclusive": end.isoformat().replace("+00:00", "Z"),
        "scope": {
            "facility_id": str(facility_id) if facility_id else None,
            "washroom_id": str(washroom_id) if washroom_id else None,
        },
        "source_modes": list(sources),
        "ordering": ["observed_at_utc", "record_type", "record_id"],
        "csv_sha256": digest,
        "record_count": len(records),
        "record_counts_by_type": counts,
        "included_fields": CSV_FIELDS,
        "excluded_privacy_fields": ["user IDs", "notes", "evidence references", "email addresses"],
        "human_inspection_labels_are_not_sensor_measurements": True,
    }
    manifest_bytes = (json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "utf-8"
    )
    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, content in (("data.csv", csv_bytes), ("manifest.json", manifest_bytes)):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            archive.writestr(info, content, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    bundle_bytes = bundle.getvalue()
    db.add(
        AuditLog(
            id=uuid4(),
            organization_id=auth.user.organization_id,
            actor_user_id=auth.user.id,
            action="research.export",
            resource_type="research_export",
            resource_id=digest,
            outcome="success",
            metadata_json={
                "record_count": len(records),
                "manifest_version": manifest["manifest_version"],
            },
        )
    )
    db.commit()
    return Response(
        content=bundle_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="iotsense-research-export.zip"',
            "X-IoTSense-CSV-SHA256": digest,
            "X-IoTSense-Record-Count": str(len(records)),
        },
    )
