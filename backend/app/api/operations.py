from __future__ import annotations

# FastAPI dependencies are intentionally declared in endpoint parameter defaults.
# ruff: noqa: B008
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.api.auth import AuthContext, require_csrf, require_roles
from app.db.session import get_db
from app.models import (
    AlertEvent,
    AuditLog,
    CleaningConfirmation,
    CleaningEvent,
    CleaningTask,
    Device,
    Facility,
    HygieneScore,
    Incident,
    Sensor,
    SensorReading,
    TelemetryEvent,
    User,
    Washroom,
)
from app.services.cleaning_response import (
    MQ135TrendSample,
    assess_cleaning_response_trend,
    calibration_is_approved,
)

router = APIRouter(tags=["Alerts", "Cleaning"])


def _problem(code: int, key: str, title: str, detail: str) -> HTTPException:
    return HTTPException(code, detail={"code": key, "title": title, "detail": detail})


def _scope(auth: AuthContext, db: Session, washroom_id: UUID) -> bool:
    if auth.user.role == "super_admin":
        return db.scalar(select(Washroom.id).where(Washroom.id == washroom_id)) is not None
    return (
        db.scalar(
            select(Washroom.id)
            .join(Facility, Facility.id == Washroom.facility_id)
            .where(
                Washroom.id == washroom_id, Facility.organization_id == auth.user.organization_id
            )
        )
        is not None
    )


def _audit(
    db: Session,
    auth: AuthContext,
    washroom_id: UUID,
    action: str,
    kind: str,
    item_id: UUID,
    metadata: dict | None = None,
) -> None:
    org_id = db.scalar(
        select(Facility.organization_id)
        .join(Washroom, Washroom.facility_id == Facility.id)
        .where(Washroom.id == washroom_id)
    )
    db.add(
        AuditLog(
            id=uuid4(),
            organization_id=org_id,
            actor_user_id=auth.user.id,
            action=action,
            resource_type=kind,
            resource_id=str(item_id),
            outcome="success",
            metadata_json=metadata or {},
        )
    )


class NoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str | None = Field(default=None, max_length=1000)

    @field_validator("note")
    @classmethod
    def trim_note(cls, value: str | None) -> str | None:
        value = value.strip() if value else None
        return value or None


class CreateTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    washroom_id: UUID
    incident_id: UUID | None = None
    title: str = Field(min_length=1, max_length=160)
    assignee_id: UUID | None = None
    due_at: datetime | None = None

    @field_validator("title")
    @classmethod
    def trim_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Title cannot be blank.")
        return value

    @field_validator("due_at")
    @classmethod
    def due_at_has_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("due_at must include a timezone.")
        return value.astimezone(UTC) if value else None


class CompleteTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str | None = Field(default=None, max_length=2000)
    evidence_reference: str | None = Field(default=None, max_length=500)


class CleaningConfirmationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: str = Field(pattern="^(confirmed|rework_required)$")
    note: str = Field(min_length=1, max_length=2000)
    evidence_reference: str | None = Field(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def trim_confirmation_note(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("An inspection note is required.")
        return value


class CancelTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def trim_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A cancellation reason is required.")
        return value


def _incident_data(incident: Incident) -> dict:
    return {
        "id": incident.id,
        "washroom_id": incident.washroom_id,
        "title": incident.title,
        "severity": incident.severity,
        "status": incident.status,
        "opened_at": incident.opened_at,
        "updated_at": incident.updated_at,
        "resolved_at": incident.resolved_at,
        "source_mode": incident.source_mode,
        "evidence_summary": "MQ-135 relative index alert; see linked telemetry evidence.",
    }


def _task_data(db: Session, task: CleaningTask) -> dict:
    events = list(
        db.scalars(
            select(CleaningEvent)
            .where(CleaningEvent.task_id == task.id)
            .order_by(CleaningEvent.occurred_at, CleaningEvent.id)
        )
    )
    return {
        "id": task.id,
        "washroom_id": task.washroom_id,
        "incident_id": task.incident_id,
        "title": task.title,
        "status": task.status,
        "assignee_id": task.assignee_user_id,
        "due_at": task.due_at,
        "started_at": task.started_at,
        "completed_at": task.completed_at,
        "created_at": task.created_at,
        "events": [
            {
                "id": e.id,
                "event_type": e.event_type,
                "actor_id": e.actor_user_id,
                "occurred_at": e.occurred_at,
                "note": e.note,
                "evidence_reference": e.evidence_reference,
            }
            for e in events
        ],
    }


def _confirmation_data(row: CleaningConfirmation, recovery_at: datetime | None = None) -> dict:
    duration = (
        max(0, int((recovery_at - row.confirmed_at).total_seconds()))
        if recovery_at is not None
        else None
    )
    return {
        "id": row.id,
        "task_id": row.task_id,
        "washroom_id": row.washroom_id,
        "verifier_id": row.verifier_user_id,
        "outcome": row.outcome,
        "confirmed_at": row.confirmed_at,
        "note": row.note,
        "evidence_reference": row.evidence_reference,
        "environmental_recovery_at": recovery_at,
        "recovery_seconds": duration,
    }


def _authorized_task(auth: AuthContext, db: Session, task_id: UUID) -> CleaningTask:
    task = db.scalar(select(CleaningTask).where(CleaningTask.id == task_id).with_for_update())
    if task is None or not _scope(auth, db, task.washroom_id):
        raise _problem(
            404, "task_not_found", "Task not found", "The requested task does not exist."
        )
    return task


@router.get("/alerts")
def list_alerts(
    page: int = 1,
    page_size: int = 50,
    status_filter: str | None = Query(default=None, alias="status"),
    auth: AuthContext = Depends(
        require_roles("super_admin", "facility_admin", "maintenance_staff", "viewer")
    ),
    db: Session = Depends(get_db),
) -> dict:
    if page < 1 or not 1 <= page_size <= 200:
        raise _problem(
            422,
            "invalid_pagination",
            "Invalid pagination",
            "Use page >= 1 and page_size from 1 to 200.",
        )
    if status_filter is not None and status_filter not in {"open", "acknowledged", "resolved"}:
        raise _problem(
            422, "invalid_status", "Invalid status", "Use open, acknowledged, or resolved."
        )
    scoped = select(Washroom.id).join(Facility, Facility.id == Washroom.facility_id)
    if auth.user.role != "super_admin":
        scoped = scoped.where(Facility.organization_id == auth.user.organization_id)
    query = select(Incident).where(Incident.washroom_id.in_(scoped))
    count_query = select(func.count()).select_from(Incident).where(Incident.washroom_id.in_(scoped))
    if status_filter:
        query = query.where(Incident.status == status_filter)
        count_query = count_query.where(Incident.status == status_filter)
    total = db.scalar(count_query) or 0
    rows = list(
        db.scalars(
            query.order_by(Incident.opened_at.desc(), Incident.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return {
        "items": [_incident_data(row) for row in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
        "has_more": page * page_size < total,
    }


def _incident_action(
    incident_id: UUID, target: str, note: str | None, auth: AuthContext, db: Session
) -> dict:
    if auth.user.role not in {"super_admin", "facility_admin", "maintenance_staff"}:
        raise _problem(
            403, "forbidden", "Forbidden", "You do not have permission to update incidents."
        )
    incident = db.scalar(select(Incident).where(Incident.id == incident_id).with_for_update())
    if incident is None or not _scope(auth, db, incident.washroom_id):
        raise _problem(
            404,
            "incident_not_found",
            "Incident not found",
            "The requested incident does not exist.",
        )
    allowed = {"acknowledged": {"open"}, "resolved": {"open", "acknowledged"}}
    if incident.status not in allowed[target]:
        raise _problem(
            409,
            "incident_state_conflict",
            "Incident state conflict",
            f"An incident in {incident.status} state cannot be {target}.",
        )
    now = datetime.now(UTC)
    incident.status = target
    incident.updated_at = now
    if target == "resolved":
        incident.resolved_at = now
    db.add(
        AlertEvent(
            id=uuid4(),
            incident_id=incident.id,
            event_type=target,
            actor_user_id=auth.user.id,
            occurred_at=now,
            note=note,
        )
    )
    _audit(db, auth, incident.washroom_id, f"incident.{target}", "incident", incident.id)
    db.commit()
    db.refresh(incident)
    return _incident_data(incident)


@router.post("/alerts/{incident_id}/acknowledge")
def acknowledge_alert(
    incident_id: UUID,
    payload: NoteRequest | None = None,
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return _incident_action(
        incident_id, "acknowledged", payload.note if payload else None, auth, db
    )


@router.post("/alerts/{incident_id}/resolve")
def resolve_alert(
    incident_id: UUID,
    payload: NoteRequest,
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return _incident_action(incident_id, "resolved", payload.note, auth, db)


@router.get("/cleaning/tasks")
def list_tasks(
    page: int = 1,
    page_size: int = 50,
    status_filter: str | None = Query(default=None, alias="status"),
    assignee_id: UUID | None = None,
    auth: AuthContext = Depends(
        require_roles("super_admin", "facility_admin", "maintenance_staff", "viewer")
    ),
    db: Session = Depends(get_db),
) -> dict:
    if page < 1 or not 1 <= page_size <= 200:
        raise _problem(
            422,
            "invalid_pagination",
            "Invalid pagination",
            "Use page >= 1 and page_size from 1 to 200.",
        )
    if status_filter is not None and status_filter not in {
        "assigned",
        "in_progress",
        "completed",
        "cancelled",
    }:
        raise _problem(
            422,
            "invalid_status",
            "Invalid status",
            "Use assigned, in_progress, completed, or cancelled.",
        )
    scoped = select(Washroom.id).join(Facility, Facility.id == Washroom.facility_id)
    if auth.user.role != "super_admin":
        scoped = scoped.where(Facility.organization_id == auth.user.organization_id)
    query = select(CleaningTask).where(CleaningTask.washroom_id.in_(scoped))
    count_query = (
        select(func.count()).select_from(CleaningTask).where(CleaningTask.washroom_id.in_(scoped))
    )
    if status_filter:
        query, count_query = (
            query.where(CleaningTask.status == status_filter),
            count_query.where(CleaningTask.status == status_filter),
        )
    if assignee_id:
        query, count_query = (
            query.where(CleaningTask.assignee_user_id == assignee_id),
            count_query.where(CleaningTask.assignee_user_id == assignee_id),
        )
    total = db.scalar(count_query) or 0
    rows = list(
        db.scalars(
            query.order_by(CleaningTask.created_at.desc(), CleaningTask.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return {
        "items": [_task_data(db, row) for row in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
        "has_more": page * page_size < total,
    }


@router.post("/cleaning/tasks", status_code=status.HTTP_201_CREATED)
def create_task(
    payload: CreateTaskRequest,
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    if auth.user.role not in {"super_admin", "facility_admin"}:
        raise _problem(
            403, "forbidden", "Forbidden", "Only administrators may assign cleaning tasks."
        )
    if not _scope(auth, db, payload.washroom_id):
        raise _problem(
            404,
            "washroom_not_found",
            "Washroom not found",
            "The requested washroom does not exist.",
        )
    if payload.incident_id is not None:
        incident = db.get(Incident, payload.incident_id)
        if incident is None or incident.washroom_id != payload.washroom_id:
            raise _problem(
                422,
                "incident_washroom_mismatch",
                "Incident mismatch",
                "The incident must belong to the selected washroom.",
            )
    if payload.assignee_id is not None:
        assignee = db.get(User, payload.assignee_id)
        org_id = db.scalar(
            select(Facility.organization_id)
            .join(Washroom, Washroom.facility_id == Facility.id)
            .where(Washroom.id == payload.washroom_id)
        )
        if (
            assignee is None
            or assignee.status != "active"
            or assignee.role != "maintenance_staff"
            or assignee.organization_id != org_id
        ):
            raise _problem(
                422,
                "invalid_assignee",
                "Invalid assignee",
                "Select an active maintenance staff member in this organization.",
            )
    task = CleaningTask(
        id=uuid4(),
        washroom_id=payload.washroom_id,
        incident_id=payload.incident_id,
        title=payload.title,
        status="assigned",
        assignee_user_id=payload.assignee_id,
        due_at=payload.due_at,
    )
    db.add(task)
    db.flush()
    db.add(
        CleaningEvent(
            id=uuid4(),
            task_id=task.id,
            event_type="assigned",
            actor_user_id=auth.user.id,
            note="Task assigned" if payload.assignee_id else "Task created without assignee",
        )
    )
    _audit(db, auth, task.washroom_id, "cleaning_task.create", "cleaning_task", task.id)
    db.commit()
    db.refresh(task)
    return _task_data(db, task)


@router.get("/cleaning/tasks/{task_id}")
def get_task(
    task_id: UUID,
    auth: AuthContext = Depends(
        require_roles("super_admin", "facility_admin", "maintenance_staff", "viewer")
    ),
    db: Session = Depends(get_db),
) -> dict:
    return _task_data(db, _authorized_task(auth, db, task_id))


def _task_mutation(
    task_id: UUID,
    auth: AuthContext,
    db: Session,
    *,
    transition: str,
    note: str | None = None,
    evidence_reference: str | None = None,
) -> dict:
    task = _authorized_task(auth, db, task_id)
    if transition in {"start", "complete"}:
        if auth.user.role == "maintenance_staff":
            if task.assignee_user_id != auth.user.id:
                raise _problem(
                    403,
                    "task_not_assigned",
                    "Task not assigned",
                    "Only the assigned staff member may update this task.",
                )
        elif auth.user.role not in {"facility_admin", "super_admin"}:
            raise _problem(
                403, "forbidden", "Forbidden", "You do not have permission to update tasks."
            )
    else:
        if auth.user.role not in {"facility_admin", "super_admin"}:
            raise _problem(
                403, "forbidden", "Forbidden", "Only administrators may cancel cleaning tasks."
            )
    now = datetime.now(UTC)
    expected = {
        "start": "assigned",
        "complete": "in_progress",
        "cancel": {"assigned", "in_progress"},
    }[transition]
    allowed = expected if isinstance(expected, set) else {expected}
    if task.status not in allowed:
        raise _problem(
            409,
            "task_state_conflict",
            "Task state conflict",
            f"A task in {task.status} state cannot be {transition}ed.",
        )
    event_type = {"start": "started", "complete": "completed", "cancel": "cancelled"}[transition]
    if transition == "start":
        task.status, task.started_at = "in_progress", now
    elif transition == "complete":
        task.status, task.completed_at = "completed", now
    else:
        task.status = "cancelled"
    task.updated_at = now
    db.add(
        CleaningEvent(
            id=uuid4(),
            task_id=task.id,
            event_type=event_type,
            actor_user_id=auth.user.id,
            occurred_at=now,
            note=note,
            evidence_reference=evidence_reference,
        )
    )
    _audit(db, auth, task.washroom_id, f"cleaning_task.{event_type}", "cleaning_task", task.id)
    db.commit()
    db.refresh(task)
    return _task_data(db, task)


@router.post("/cleaning/tasks/{task_id}/start")
def start_task(
    task_id: UUID, auth: AuthContext = Depends(require_csrf), db: Session = Depends(get_db)
) -> dict:
    return _task_mutation(task_id, auth, db, transition="start")


@router.post("/cleaning/tasks/{task_id}/complete")
def complete_task(
    task_id: UUID,
    payload: CompleteTaskRequest,
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return _task_mutation(
        task_id,
        auth,
        db,
        transition="complete",
        note=payload.note,
        evidence_reference=payload.evidence_reference,
    )


@router.post("/cleaning/tasks/{task_id}/cancel")
def cancel_task(
    task_id: UUID,
    payload: CancelTaskRequest,
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return _task_mutation(task_id, auth, db, transition="cancel", note=payload.reason)


@router.post("/cleaning/tasks/{task_id}/confirm")
def confirm_cleaning(
    task_id: UUID,
    payload: CleaningConfirmationRequest,
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    """Record an independent, human inspection; task completion remains self-reported."""
    if auth.user.role not in {"super_admin", "facility_admin"}:
        raise _problem(
            403,
            "confirmation_forbidden",
            "Forbidden",
            "Only an independent facility reviewer may confirm cleaning.",
        )
    task = _authorized_task(auth, db, task_id)
    if task.status != "completed":
        raise _problem(
            409,
            "task_not_completed",
            "Task not completed",
            "A task must be staff-completed before inspection.",
        )
    completion_actor = db.scalar(
        select(CleaningEvent.actor_user_id)
        .where(CleaningEvent.task_id == task.id, CleaningEvent.event_type == "completed")
        .order_by(CleaningEvent.occurred_at.desc(), CleaningEvent.id.desc())
        .limit(1)
    )
    if auth.user.id in {task.assignee_user_id, completion_actor}:
        raise _problem(
            403,
            "independent_verifier_required",
            "Independent reviewer required",
            "The assigned cleaner and task completer cannot confirm their own work.",
        )
    now = datetime.now(UTC)
    confirmation = CleaningConfirmation(
        id=uuid4(),
        task_id=task.id,
        washroom_id=task.washroom_id,
        verifier_user_id=auth.user.id,
        outcome=payload.outcome,
        confirmed_at=now,
        note=payload.note,
        evidence_reference=payload.evidence_reference,
    )
    db.add(confirmation)
    db.add(
        CleaningEvent(
            id=uuid4(),
            task_id=task.id,
            event_type=(
                "independently_confirmed" if payload.outcome == "confirmed" else "rework_required"
            ),
            actor_user_id=auth.user.id,
            occurred_at=now,
            note=payload.note,
            evidence_reference=payload.evidence_reference,
        )
    )
    if payload.outcome == "rework_required":
        task.status = "in_progress"
        task.completed_at = None
        task.updated_at = now
        _audit(
            db,
            auth,
            task.washroom_id,
            "cleaning_task.reopened_for_rework",
            "cleaning_task",
            task.id,
        )
    _audit(
        db,
        auth,
        task.washroom_id,
        f"cleaning.{payload.outcome}",
        "cleaning_confirmation",
        confirmation.id,
        {"task_id": str(task.id), "outcome": payload.outcome},
    )
    db.commit()
    db.refresh(confirmation)
    return _confirmation_data(confirmation)


@router.get("/cleaning/recovery")
def cleaning_recovery(
    washroom_id: UUID | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    auth: AuthContext = Depends(
        require_roles("super_admin", "facility_admin", "maintenance_staff", "viewer")
    ),
    db: Session = Depends(get_db),
) -> dict:
    """Report time from independent confirmation to first later valid physical clean score."""
    scoped = select(Washroom.id).join(Facility, Facility.id == Washroom.facility_id)
    if auth.user.role != "super_admin":
        scoped = scoped.where(Facility.organization_id == auth.user.organization_id)
    if washroom_id is not None:
        scoped = scoped.where(Washroom.id == washroom_id)
    confirmations = list(
        db.scalars(
            select(CleaningConfirmation)
            .where(CleaningConfirmation.washroom_id.in_(scoped))
            .order_by(CleaningConfirmation.confirmed_at.desc(), CleaningConfirmation.id)
            .limit(limit)
        )
    )
    recoverable = [row for row in confirmations if row.outcome == "confirmed"]
    scores_by_room: dict[UUID, list[HygieneScore]] = {}
    trend_samples_by_room: dict[UUID, list[MQ135TrendSample]] = {}
    if recoverable:
        score_rows = db.scalars(
            select(HygieneScore)
            .where(
                HygieneScore.washroom_id.in_({row.washroom_id for row in recoverable}),
                HygieneScore.quality == "valid",
                HygieneScore.source_mode == "live_hardware",
                HygieneScore.classification == "clean",
                HygieneScore.value.is_not(None),
            )
            .order_by(HygieneScore.calculated_at, HygieneScore.id)
        )
        for score in score_rows:
            scores_by_room.setdefault(score.washroom_id, []).append(score)
        trend_windows = [
            and_(
                Device.washroom_id == row.washroom_id,
                SensorReading.observed_at >= row.confirmed_at - timedelta(seconds=300),
                SensorReading.observed_at <= row.confirmed_at + timedelta(seconds=300),
            )
            for row in recoverable
        ]
        trend_rows = db.execute(
            select(Device.washroom_id, SensorReading, Sensor, TelemetryEvent)
            .join(TelemetryEvent, TelemetryEvent.id == SensorReading.telemetry_event_id)
            .join(Device, Device.id == TelemetryEvent.device_id)
            .outerjoin(Sensor, Sensor.id == SensorReading.sensor_id)
            .where(
                Device.washroom_id.in_({row.washroom_id for row in recoverable}),
                TelemetryEvent.source_mode == "live_hardware",
                TelemetryEvent.validation_result == "accepted",
                SensorReading.sensor_key == "mq135",
                SensorReading.metric == "relative_index",
                or_(*trend_windows),
            )
            .order_by(SensorReading.observed_at, SensorReading.id)
        ).all()
        for room_id, reading, sensor, event in trend_rows:
            metadata = (
                sensor.calibration_metadata
                if sensor is not None and isinstance(sensor.calibration_metadata, dict)
                else {}
            )
            trend_samples_by_room.setdefault(room_id, []).append(
                MQ135TrendSample(
                    id=reading.id,
                    value=float(reading.raw_value) if reading.raw_value is not None else None,
                    unit=reading.unit,
                    quality=reading.quality,
                    source_mode=event.source_mode,
                    observed_at=(
                        reading.observed_at.replace(tzinfo=UTC)
                        if reading.observed_at.tzinfo is None
                        else reading.observed_at
                    ),
                    calibration_approved=calibration_is_approved(metadata),
                    sensor_id=sensor.id if sensor is not None else None,
                )
            )
    items = []
    durations = []
    for row in confirmations:
        score = (
            next(
                (
                    candidate
                    for candidate in scores_by_room.get(row.washroom_id, [])
                    if candidate.calculated_at >= row.confirmed_at
                ),
                None,
            )
            if row.outcome == "confirmed"
            else None
        )
        item = _confirmation_data(row, score.calculated_at if score else None)
        item["environmental_recovery_score_id"] = score.id if score else None
        item["sensor_response_trend"] = assess_cleaning_response_trend(
            outcome=row.outcome,
            confirmed_at=(
                row.confirmed_at.replace(tzinfo=UTC)
                if row.confirmed_at.tzinfo is None
                else row.confirmed_at
            ),
            samples=trend_samples_by_room.get(row.washroom_id, []),
        )
        items.append(item)
        if item["recovery_seconds"] is not None:
            durations.append(item["recovery_seconds"])
    durations.sort()
    median = None
    if durations:
        middle = len(durations) // 2
        median = (
            durations[middle]
            if len(durations) % 2
            else round((durations[middle - 1] + durations[middle]) / 2, 1)
        )
    confirmed_count = len(recoverable)
    recovered_count = len(durations)
    return {
        "eri_version": "eri-v1",
        "definition": (
            "Environmental Recovery Indicator (ERI) coverage is the share of independent "
            "cleaning confirmations followed by a valid, physical, classified-clean backend "
            "score. Median recovery time is reported for recovered cases only."
        ),
        "window_start": "independent confirmation timestamp",
        "recovery_evidence": (
            "valid live_hardware HygieneScore classified clean; simulated, invalid, "
            "uncalibrated and missing scores are excluded"
        ),
        "eri": {
            "confirmed_cleanings": confirmed_count,
            "with_observed_recovery": recovered_count,
            "recovery_coverage_percent": round(100 * recovered_count / confirmed_count, 1)
            if confirmed_count
            else None,
            "median_recovery_seconds": median,
        },
        "items": items,
        "limit": limit,
    }
