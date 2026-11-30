"""Persist one evidence-aware score evaluation alongside an accepted telemetry event."""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import HygieneScore, Incident, ScoreInput, Sensor, SensorReading, TelemetryEvent
from app.services.rules_v1 import Evaluation, Observation, RuleConfig, ScoreBands, evaluate


def _approved_sensor_calibration(metadata: dict[str, object]) -> bool:
    approval = metadata.get("approval")
    return (
        isinstance(approval, dict)
        and approval.get("status") == "approved"
        and isinstance(approval.get("approved_by"), str)
        and bool(approval["approved_by"].strip())
        and isinstance(approval.get("approved_at"), str)
        and bool(metadata.get("calibration_version"))
    )


def _rule_config() -> RuleConfig:
    settings = get_settings()
    bands = None
    if settings.hygiene_score_clean_min is not None:
        bands = ScoreBands(
            clean_min=settings.hygiene_score_clean_min,
            moderate_min=settings.hygiene_score_moderate_min,  # type: ignore[arg-type]
            version=settings.hygiene_score_bands_version,
            approved_by=settings.hygiene_score_approved_by,
        )
    return RuleConfig(stale_after_seconds=settings.hygiene_score_stale_after_seconds, score_bands=bands)


def persist_event_score(db: Session, *, washroom_id: UUID, event: TelemetryEvent) -> tuple[HygieneScore, Evaluation]:
    """Evaluate only physical MQ-135 relative-index observations in this event.

    Raw ADC counts, MQ-3, BME680, sample data and unapproved calibration metadata
    cannot contribute to a numeric score. An unknown result is persisted so the
    dashboard can explain why the current evidence is insufficient.
    """
    joined = db.execute(
        select(SensorReading, Sensor)
        .outerjoin(Sensor, Sensor.id == SensorReading.sensor_id)
        .where(SensorReading.telemetry_event_id == event.id)
        .order_by(SensorReading.sensor_key, SensorReading.metric)
    ).all()
    observations: list[Observation] = []
    calibration_by_id: dict[UUID, dict[str, object]] = {}
    for reading, sensor in joined:
        if reading.sensor_key != "mq135" or reading.metric != "relative_index":
            continue
        calibration = dict(sensor.calibration_metadata) if sensor is not None else {}
        approved = _approved_sensor_calibration(calibration)
        effective_quality = "valid" if approved and reading.quality in {"valid", "uncalibrated"} else reading.quality
        observation = Observation(
            id=reading.id,
            sensor_key=reading.sensor_key,
            metric=reading.metric,
            value=float(reading.raw_value) if reading.raw_value is not None else None,
            unit=reading.unit,
            quality=effective_quality,
            # PostgreSQL preserves timezone=True; SQLite test fixtures return UTC-naive values.
            observed_at=(reading.observed_at.replace(tzinfo=UTC) if reading.observed_at.tzinfo is None else reading.observed_at),
            calibration_metadata=calibration,
        )
        observations.append(observation)
        calibration_by_id[reading.id] = calibration

    config = _rule_config()
    now = datetime.now(UTC)
    open_incident = db.scalar(select(Incident.id).where(
        Incident.washroom_id == washroom_id,
        Incident.source_mode == "live_hardware",
        Incident.status.in_(("open", "acknowledged")),
    ).limit(1))
    last_alert_at = db.scalar(select(Incident.opened_at).where(
        Incident.washroom_id == washroom_id,
        Incident.source_mode == "live_hardware",
        Incident.deduplication_key.is_not(None),
    ).order_by(Incident.opened_at.desc()).limit(1))
    if last_alert_at is not None and last_alert_at.tzinfo is None:
        last_alert_at = last_alert_at.replace(tzinfo=UTC)
    result = evaluate(
        washroom_id=washroom_id, observations=observations, now=now, config=config,
        has_open_alert=open_incident is not None, last_alert_at=last_alert_at,
    )
    explanation = list(result.explanation)
    if config.score_bands is None:
        explanation.append("No approved score bands are configured; numeric classification remains disabled.")
    else:
        explanation.append(
            f"Score bands {config.score_bands.version}: clean >= {config.score_bands.clean_min}, "
            f"moderate >= {config.score_bands.moderate_min}; configured by {config.score_bands.approved_by}."
        )

    score = HygieneScore(
        id=uuid4(),
        washroom_id=washroom_id,
        value=result.score,
        classification=result.classification,
        algorithm_version=result.algorithm_version,
        quality=result.quality,
        source_mode="live_hardware",
        calculated_at=now,
        explanation=explanation,
    )
    db.add(score)
    db.flush()

    included_ids = set(result.input_observation_ids)
    risk_by_id: dict[UUID, float] = {}
    for observation in observations:
        if observation.id not in included_ids or observation.value is None:
            continue
        baseline = float(observation.calibration_metadata["baseline_index"])
        attention = float(observation.calibration_metadata["attention_index"])
        risk_by_id[observation.id] = min(100.0, max(0.0, (observation.value - baseline) / (attention - baseline) * 100.0))
    weight = 1.0 / len(included_ids) if included_ids else None
    for observation in observations:
        used = observation.id in included_ids
        calibration = calibration_by_id[observation.id]
        approval = calibration.get("approval")
        approval_by = approval.get("approved_by", "unapproved") if isinstance(approval, dict) else "unapproved"
        calibration_reference = {
            "version": calibration.get("calibration_version"),
            "baseline_index": calibration.get("baseline_index"),
            "attention_index": calibration.get("attention_index"),
            "approved_by": approval_by,
        }
        db.add(ScoreInput(
            id=uuid4(),
            hygiene_score_id=score.id,
            sensor_reading_id=observation.id,
            contribution=Decimal(str(risk_by_id[observation.id])) if used else None,
            weight=Decimal(str(weight)) if used and weight is not None else None,
            explanation=(
                f"Included MQ-135 relative index {observation.value}; normalized risk {risk_by_id[observation.id]:.3f}%; "
                f"calibration={calibration_reference}"
                if used else f"Excluded from numeric score; evidence quality is {observation.quality}; calibration={calibration_reference}."
            ),
        ))
    return score, result
