"""Persistent, validity-aware alert deterioration and recovery state machine."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models import (
    AlertEvent,
    Device,
    Incident,
    Sensor,
    SensorReading,
    TelemetryEvent,
    WashroomAlertState,
)

DETERIORATION_SECONDS = 120
RECOVERY_SECONDS = 120
CONTINUITY_GAP_SECONDS = 30
STALE_AFTER_SECONDS = 300


@dataclass(frozen=True)
class AlertTransition:
    state: str
    incident: Incident | None = None
    opened: bool = False
    event_type: str | None = None


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _approved_alert_config(metadata: object) -> tuple[str, float, str] | None:
    if not isinstance(metadata, dict):
        return None
    approval = metadata.get("approval")
    version = metadata.get("calibration_version")
    threshold = _finite_number(metadata.get("alert_index"))
    baseline = _finite_number(metadata.get("baseline_index"))
    attention = _finite_number(metadata.get("attention_index"))
    severity = metadata.get("alert_severity")
    if (
        not isinstance(approval, dict)
        or approval.get("status") != "approved"
        or not isinstance(approval.get("approved_by"), str)
        or not approval["approved_by"].strip()
        or not isinstance(approval.get("approved_at"), str)
        or not isinstance(version, str)
        or not version.strip()
        or baseline is None
        or attention is None
        or not 0 <= baseline < attention <= 100
        or threshold is None
        or not baseline < threshold <= 100
        or not isinstance(severity, str)
        or severity not in {"low", "medium", "high"}
    ):
        return None
    try:
        approved_at = datetime.fromisoformat(approval["approved_at"].replace("Z", "+00:00"))
    except ValueError:
        return None
    if approved_at.tzinfo is None or approved_at.utcoffset() is None:
        return None
    return version, threshold, severity


def _latest_signal(
    db: Session, washroom_id: UUID, now: datetime, telemetry_event_id: UUID | None
):
    query = (
        select(SensorReading, Sensor, TelemetryEvent)
        .join(Sensor, Sensor.id == SensorReading.sensor_id)
        .join(Device, Device.id == Sensor.device_id)
        .join(TelemetryEvent, TelemetryEvent.id == SensorReading.telemetry_event_id)
        .where(
            Device.washroom_id == washroom_id,
            Sensor.sensor_key == "mq135",
            SensorReading.sensor_key == "mq135",
            SensorReading.metric == "relative_index",
            TelemetryEvent.source_mode == "live_hardware",
            TelemetryEvent.validation_result == "accepted",
        )
        .order_by(TelemetryEvent.received_at.desc(), TelemetryEvent.sequence.desc())
        .limit(1)
    )
    if telemetry_event_id is not None:
        query = query.where(TelemetryEvent.id == telemetry_event_id)
    rows = db.execute(query).first()
    if rows is None:
        return None
    reading, sensor, _event = rows
    config = _approved_alert_config(sensor.calibration_metadata)
    value = _finite_number(reading.raw_value)
    observed_at = _utc(reading.observed_at)
    if (
        config is None
        or reading.quality not in {"valid", "uncalibrated"}
        or reading.unit != "1"
        or value is None
        or not 0 <= value <= 100
        or observed_at is None
        or observed_at > now
        or now - observed_at > timedelta(seconds=STALE_AFTER_SECONDS)
    ):
        return None
    version, threshold, severity = config
    return value >= threshold, reading.id, observed_at, version, severity


def _state_row(db: Session, washroom_id: UUID, now: datetime) -> WashroomAlertState:
    bind = db.get_bind()
    dialect = bind.dialect.name
    values = {
        "id": uuid4(),
        "washroom_id": washroom_id,
        "state": "unavailable",
        "last_transition_at": now,
    }
    if dialect == "postgresql":
        db.execute(
            pg_insert(WashroomAlertState)
            .values(**values)
            .on_conflict_do_nothing(index_elements=[WashroomAlertState.washroom_id])
        )
    elif dialect == "sqlite":
        db.execute(
            sqlite_insert(WashroomAlertState)
            .values(**values)
            .on_conflict_do_nothing(index_elements=[WashroomAlertState.washroom_id])
        )
    else:
        if db.scalar(
            select(WashroomAlertState.id).where(WashroomAlertState.washroom_id == washroom_id)
        ) is None:
            db.add(WashroomAlertState(**values))
            db.flush()
    state = db.scalar(
        select(WashroomAlertState)
        .where(WashroomAlertState.washroom_id == washroom_id)
        .with_for_update()
    )
    if state is None:
        raise RuntimeError("Could not create washroom alert state.")
    return state


def _record_transition(
    db: Session,
    state: WashroomAlertState,
    incident: Incident | None,
    event_type: str,
    now: datetime,
    *,
    note: str,
) -> None:
    if incident is not None:
        db.add(
            AlertEvent(
                id=uuid4(),
                incident_id=incident.id,
                event_type=event_type,
                occurred_at=now,
                note=note,
                metadata_json={"state": state.state, "source_mode": "live_hardware"},
            )
        )


def process_alert_state(
    db: Session,
    *,
    washroom_id: UUID,
    now: datetime | None = None,
    telemetry_event_id: UUID | None = None,
) -> AlertTransition:
    """Advance one washroom state from its newest physical MQ-135 observation.

    Both timers are based on server receipt/evaluation time, must be supported by
    valid observations no more than 30 seconds apart, and survive process restarts.
    Missing, invalid, uncalibrated or stale input moves the state to unavailable;
    an existing incident remains open until valid recovery evidence persists.
    """
    evaluated_at = _utc(now or datetime.now(UTC))
    assert evaluated_at is not None
    state = _state_row(db, washroom_id, evaluated_at)
    previous_state = state.state
    incident = db.get(Incident, state.incident_id) if state.incident_id else None
    if incident is not None and incident.status not in {"open", "acknowledged"}:
        incident = None
        state.incident_id = None
    if incident is None:
        # Link incidents opened by the pre-Phase-6 path before allowing a new episode.
        incident = db.scalar(
            select(Incident)
            .where(
                Incident.washroom_id == washroom_id,
                Incident.source_mode == "live_hardware",
                Incident.status.in_(("open", "acknowledged")),
            )
            .order_by(Incident.opened_at.desc())
            .limit(1)
            .with_for_update()
        )
        if incident is not None:
            state.incident_id = incident.id

    signal = _latest_signal(db, washroom_id, evaluated_at, telemetry_event_id)
    if signal is None:
        state.state = "unavailable"
        state.deterioration_since = None
        state.recovery_since = None
        if previous_state != state.state:
            state.last_transition_at = evaluated_at
            _record_transition(
                db, state, incident, "unavailable", evaluated_at,
                note=(
                    "Alert evaluation is unavailable because current calibrated physical "
                    "evidence is missing, invalid, or stale."
                ),
            )
        event_type = "unavailable" if previous_state != state.state else None
        return AlertTransition(state.state, incident, event_type=event_type)

    high, _reading_id, observed_at, calibration_version, severity = signal
    last_valid_at = _utc(state.last_valid_at)
    continuous = (
        last_valid_at is not None
        and evaluated_at - last_valid_at <= timedelta(seconds=CONTINUITY_GAP_SECONDS)
        and state.calibration_version == calibration_version
    )
    if not continuous:
        state.deterioration_since = None
        state.recovery_since = None
    state.last_valid_at = evaluated_at
    state.calibration_version = calibration_version

    if incident is not None:
        if high:
            state.state = "active"
            state.recovery_since = None
            state.deterioration_since = None
        else:
            recovery_since = _utc(state.recovery_since)
            if state.state != "recovery_pending" or recovery_since is None:
                state.recovery_since = evaluated_at
                state.state = "recovery_pending"
            elif evaluated_at - recovery_since >= timedelta(seconds=RECOVERY_SECONDS):
                incident.status = "resolved"
                incident.updated_at = evaluated_at
                incident.resolved_at = evaluated_at
                state.state = "normal"
                state.incident_id = None
                state.recovery_since = None
                state.last_transition_at = evaluated_at
                _record_transition(
                    db, state, incident, "recovered", evaluated_at,
                    note=(
                        "The calibrated MQ-135 signal remained below its alert threshold "
                        "for the recovery interval. This is not independent cleaning "
                        "verification."
                    ),
                )
                return AlertTransition(state.state, incident, event_type="recovered")
    elif high:
        deterioration_since = _utc(state.deterioration_since)
        if state.state != "deterioration_pending" or deterioration_since is None:
            state.deterioration_since = evaluated_at
            state.state = "deterioration_pending"
        elif evaluated_at - deterioration_since >= timedelta(seconds=DETERIORATION_SECONDS):
            incident = Incident(
                id=uuid4(),
                washroom_id=washroom_id,
                incident_type="mq135_relative_index",
                title="Calibrated MQ-135 relative index remained above its alert threshold",
                severity=severity,
                status="open",
                opened_at=evaluated_at,
                updated_at=evaluated_at,
                deduplication_key=(
                    f"phase6:{washroom_id}:mq135:{calibration_version}:"
                    f"{deterioration_since.isoformat()}"
                ),
                evidence_start=deterioration_since,
                evidence_end=observed_at,
                source_mode="live_hardware",
            )
            db.add(incident)
            db.flush()
            state.incident_id = incident.id
            state.state = "active"
            state.deterioration_since = None
            state.last_transition_at = evaluated_at
            _record_transition(
                db, state, incident, "created", evaluated_at,
                note=f"Persistent deterioration confirmed for {DETERIORATION_SECONDS} seconds.",
            )
            return AlertTransition(state.state, incident, opened=True, event_type="created")
    else:
        state.state = "normal"
        state.deterioration_since = None
        state.recovery_since = None

    if state.state != previous_state:
        state.last_transition_at = evaluated_at
        event_type = "recovery_started" if state.state == "recovery_pending" else state.state
        _record_transition(
            db, state, incident, event_type, evaluated_at,
            note=f"Alert state changed from {previous_state} to {state.state}.",
        )
    event_type = state.state if state.state != previous_state else None
    return AlertTransition(state.state, incident, event_type=event_type)


def mark_stale_alert_states(db: Session, *, now: datetime | None = None) -> int:
    """Mark silent washrooms unavailable; safe to call repeatedly from app workers."""
    evaluated_at = _utc(now or datetime.now(UTC))
    assert evaluated_at is not None
    cutoff = evaluated_at - timedelta(seconds=STALE_AFTER_SECONDS)
    states = db.scalars(
        select(WashroomAlertState)
        .where(
            WashroomAlertState.last_valid_at.is_not(None),
            WashroomAlertState.last_valid_at < cutoff,
            WashroomAlertState.state != "unavailable",
        )
        .with_for_update(skip_locked=True)
    ).all()
    for state in states:
        incident = db.get(Incident, state.incident_id) if state.incident_id else None
        state.state = "unavailable"
        state.deterioration_since = None
        state.recovery_since = None
        state.last_transition_at = evaluated_at
        _record_transition(
            db, state, incident, "unavailable", evaluated_at,
            note=(
                "No fresh calibrated physical observation arrived before the alert-state "
                "freshness limit."
            ),
        )
    if states:
        db.commit()
    return len(states)
