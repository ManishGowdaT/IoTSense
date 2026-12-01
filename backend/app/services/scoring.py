"""Persist one evidence-aware score evaluation alongside an accepted telemetry event."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from math import isfinite
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    Device,
    Facility,
    HygieneScore,
    Incident,
    ScoreInput,
    Sensor,
    SensorReading,
    TelemetryEvent,
    Washroom,
)
from app.services.fusion_v1 import (
    CHANNEL_BY_KEY,
    CHANNELS,
    ChannelCalibration,
    FusionConfig,
    FusionEvaluation,
    FusionObservation,
    evaluate_fusion,
)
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


def _score_bands(settings) -> ScoreBands | None:
    bands = None
    if settings.hygiene_score_clean_min is not None:
        bands = ScoreBands(
            clean_min=settings.hygiene_score_clean_min,
            moderate_min=settings.hygiene_score_moderate_min,  # type: ignore[arg-type]
            version=settings.hygiene_score_bands_version,
            approved_by=settings.hygiene_score_approved_by,
        )
    return bands


def _rule_config(settings=None) -> RuleConfig:
    settings = settings or get_settings()
    return RuleConfig(
        stale_after_seconds=settings.hygiene_score_stale_after_seconds,
        score_bands=_score_bands(settings),
    )


def _fusion_configuration(db: Session, *, washroom_id: UUID, settings, now: datetime):
    rows = db.execute(
        select(Sensor, Facility.id)
        .join(Device, Device.id == Sensor.device_id)
        .join(Washroom, Washroom.id == Device.washroom_id)
        .join(Facility, Facility.id == Washroom.facility_id)
        .where(Washroom.id == washroom_id)
        .order_by(Sensor.sensor_key, Sensor.id)
    ).all()
    if not rows:
        return None, []
    site_ids = {site_id for _, site_id in rows}
    if len(site_ids) != 1:
        return None, []
    site_id = next(iter(site_ids))
    channel_calibrations: dict[str, ChannelCalibration] = {}
    ambiguous_channels: set[str] = set()
    site_records: list[tuple[str, dict[str, object], dict[str, object]]] = []
    for sensor, _ in rows:
        metadata = (
            sensor.calibration_metadata if isinstance(sensor.calibration_metadata, dict) else {}
        )
        phase5 = metadata.get("phase5_fusion")
        if not isinstance(phase5, dict):
            continue
        approval = phase5.get("approval")
        if not isinstance(approval, dict):
            approval = {}
        if phase5.get("site_id") != str(site_id):
            continue
        site_records.append((sensor.sensor_key, phase5, approval))
        configured_channels = phase5.get("channels")
        if not isinstance(configured_channels, dict):
            continue
        for metric, values in configured_channels.items():
            key = f"{sensor.sensor_key}.{metric}"
            if key not in CHANNEL_BY_KEY or not isinstance(values, dict):
                continue
            if key in channel_calibrations or key in ambiguous_channels:
                # Multiple active sensors for one weighted channel are ambiguous.
                channel_calibrations.pop(key, None)
                ambiguous_channels.add(key)
                continue
            try:
                clean = float(values["clean_reference"])
                concern = float(values["concern_reference"])
                dataset_sha256 = str(values["dataset_sha256"])
            except (KeyError, TypeError, ValueError):
                continue
            if isfinite(clean) and isfinite(concern):
                channel_calibrations[key] = ChannelCalibration(
                    sensor.id, clean, concern, dataset_sha256
                )

    approved_records = [
        (phase5, approval)
        for _, phase5, approval in site_records
        if phase5.get("site_id") == str(site_id)
    ]
    version = "unconfigured"
    approved_by = ""
    approved_at = now
    if approved_records:
        phase5, approval = approved_records[0]
        version = str(phase5.get("version", "unconfigured"))
        approved_by = str(approval.get("approved_by", ""))
        raw_approved_at = approval.get("approved_at")
        if isinstance(raw_approved_at, str):
            try:
                approved_at = datetime.fromisoformat(raw_approved_at.replace("Z", "+00:00"))
            except ValueError:
                approved_by = ""
        else:
            approved_by = ""
        if approved_at.tzinfo is None or approved_at.utcoffset() is None:
            approved_by = ""
        if any(
            record.get("site_id") != str(site_id)
            or record.get("version") != version
            or record_approval.get("status") != "approved"
            or record_approval.get("approved_by") != approved_by
            or record_approval.get("approved_at") != raw_approved_at
            for record, record_approval in approved_records
        ):
            approved_by = ""
    config = FusionConfig(
        site_id=site_id,
        site_calibration_version=version,
        approved_by=approved_by,
        approved_at=approved_at,
        channels=channel_calibrations,
        score_bands=_score_bands(settings),
        freshness_seconds=settings.hygiene_score_stale_after_seconds,
        min_samples_per_channel=3,
    )
    return config, [sensor for sensor, _ in rows]


def _persist_fusion_score(
    db: Session, *, washroom_id: UUID, event: TelemetryEvent, settings
) -> tuple[HygieneScore, FusionEvaluation]:
    now = datetime.now(UTC)
    config, sensors = _fusion_configuration(db, washroom_id=washroom_id, settings=settings, now=now)
    if config is None or not sensors:
        config = FusionConfig(
            site_id=washroom_id,
            site_calibration_version="unconfigured",
            approved_by="",
            approved_at=now,
            channels={},
            score_bands=_score_bands(settings),
            freshness_seconds=settings.hygiene_score_stale_after_seconds,
        )
    sensor_ids = [sensor.id for sensor in sensors]
    window = timedelta(seconds=settings.hygiene_score_stale_after_seconds)
    joined = (
        db.execute(
            select(SensorReading, Sensor, TelemetryEvent)
            .join(Sensor, Sensor.id == SensorReading.sensor_id)
            .join(TelemetryEvent, TelemetryEvent.id == SensorReading.telemetry_event_id)
            .where(
                Sensor.id.in_(sensor_ids),
                SensorReading.metric.in_(tuple(spec.metric for spec in CHANNELS)),
                SensorReading.observed_at >= now - window * 2,
            )
            .order_by(SensorReading.observed_at, SensorReading.id)
        ).all()
        if sensor_ids
        else []
    )
    observations: list[FusionObservation] = []
    reading_by_id: dict[UUID, SensorReading] = {}
    for reading, sensor, source_event in joined:
        channel_key = f"{sensor.sensor_key}.{reading.metric}"
        calibrated = config.channels.get(channel_key) if config is not None else None
        approved_site = bool(config is not None and config.approved_by.strip())
        effective_quality = reading.quality
        if (
            approved_site
            and calibrated is not None
            and calibrated.sensor_id == sensor.id
            and reading.quality in {"valid", "uncalibrated"}
        ):
            # The original persisted channel quality is preserved. An approved
            # site anchor permits its relative index to enter this evaluator.
            effective_quality = "valid"
        item = FusionObservation(
            id=reading.id,
            sensor_id=sensor.id,
            sensor_key=reading.sensor_key,
            metric=reading.metric,
            value=float(reading.raw_value) if reading.raw_value is not None else None,
            unit=reading.unit,
            quality=effective_quality,
            source_mode=source_event.source_mode,
            observed_at=(
                reading.observed_at.replace(tzinfo=UTC)
                if reading.observed_at.tzinfo is None
                else reading.observed_at
            ),
            metadata=reading.metadata_json if isinstance(reading.metadata_json, dict) else {},
        )
        observations.append(item)
        reading_by_id[reading.id] = reading
    result = evaluate_fusion(
        washroom_id=washroom_id, config=config, observations=observations, now=now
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
        explanation=list(result.explanation),
    )
    db.add(score)
    db.flush()
    channel_by_sample: dict[UUID, tuple[float, float, str]] = {}
    for contribution in result.channel_contributions:
        count = len(contribution.sample_ids)
        if count == 0:
            continue
        weight_total = Decimal(str(contribution.weight))
        value_total = Decimal(str(contribution.weighted_risk))
        base_weight = (weight_total / count).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        base_value = (value_total / count).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        used_weight = Decimal("0")
        used_value = Decimal("0")
        for index, reading_id in enumerate(contribution.sample_ids):
            current_weight = base_weight if index < count - 1 else weight_total - used_weight
            current_value = base_value if index < count - 1 else value_total - used_value
            channel_by_sample[reading_id] = (
                float(current_value),
                float(current_weight),
                contribution.key,
            )
            used_weight += current_weight
            used_value += current_value
    for observation in observations:
        reading = reading_by_id[observation.id]
        contribution = channel_by_sample.get(observation.id)
        db.add(
            ScoreInput(
                id=uuid4(),
                hygiene_score_id=score.id,
                sensor_reading_id=reading.id,
                contribution=Decimal(str(contribution[0])) if contribution else None,
                weight=Decimal(str(contribution[1])) if contribution else None,
                explanation=(
                    f"{contribution[2]}: attributed weighted contamination "
                    f"{contribution[0]:.6f}; channel calibration="
                    f"{config.site_calibration_version}."
                    if contribution
                    else f"Excluded from fusion score; evidence quality is {reading.quality}."
                ),
            )
        )
    return score, result


def persist_event_score(
    db: Session, *, washroom_id: UUID, event: TelemetryEvent
) -> tuple[HygieneScore, Evaluation | FusionEvaluation]:
    """Evaluate only physical MQ-135 relative-index observations in this event.

    Raw ADC counts, MQ-3, BME680, sample data and unapproved calibration metadata
    cannot contribute to a numeric score. An unknown result is persisted so the
    dashboard can explain why the current evidence is insufficient.
    """
    settings = get_settings()
    if settings.hygiene_score_engine == "paper-fusion-v1":
        return _persist_fusion_score(db, washroom_id=washroom_id, event=event, settings=settings)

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
        effective_quality = (
            "valid"
            if approved and reading.quality in {"valid", "uncalibrated"}
            else reading.quality
        )
        observation = Observation(
            id=reading.id,
            sensor_key=reading.sensor_key,
            metric=reading.metric,
            value=float(reading.raw_value) if reading.raw_value is not None else None,
            unit=reading.unit,
            quality=effective_quality,
            # PostgreSQL preserves timezone=True; SQLite test fixtures return UTC-naive values.
            observed_at=(
                reading.observed_at.replace(tzinfo=UTC)
                if reading.observed_at.tzinfo is None
                else reading.observed_at
            ),
            calibration_metadata=calibration,
        )
        observations.append(observation)
        calibration_by_id[reading.id] = calibration

    config = _rule_config(settings)
    now = datetime.now(UTC)
    open_incident = db.scalar(
        select(Incident.id)
        .where(
            Incident.washroom_id == washroom_id,
            Incident.source_mode == "live_hardware",
            Incident.status.in_(("open", "acknowledged")),
        )
        .limit(1)
    )
    last_alert_at = db.scalar(
        select(Incident.opened_at)
        .where(
            Incident.washroom_id == washroom_id,
            Incident.source_mode == "live_hardware",
            Incident.deduplication_key.is_not(None),
        )
        .order_by(Incident.opened_at.desc())
        .limit(1)
    )
    if last_alert_at is not None and last_alert_at.tzinfo is None:
        last_alert_at = last_alert_at.replace(tzinfo=UTC)
    result = evaluate(
        washroom_id=washroom_id,
        observations=observations,
        now=now,
        config=config,
        has_open_alert=open_incident is not None,
        last_alert_at=last_alert_at,
    )
    explanation = list(result.explanation)
    if config.score_bands is None:
        explanation.append(
            "No approved score bands are configured; numeric classification remains disabled."
        )
    else:
        explanation.append(
            f"Score bands {config.score_bands.version}: clean >= {config.score_bands.clean_min}, "
            f"moderate >= {config.score_bands.moderate_min}; "
            f"configured by {config.score_bands.approved_by}."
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
        risk_by_id[observation.id] = min(
            100.0,
            max(0.0, (observation.value - baseline) / (attention - baseline) * 100.0),
        )
    weight = 1.0 / len(included_ids) if included_ids else None
    for observation in observations:
        used = observation.id in included_ids
        calibration = calibration_by_id[observation.id]
        approval = calibration.get("approval")
        approval_by = (
            approval.get("approved_by", "unapproved")
            if isinstance(approval, dict)
            else "unapproved"
        )
        calibration_reference = {
            "version": calibration.get("calibration_version"),
            "baseline_index": calibration.get("baseline_index"),
            "attention_index": calibration.get("attention_index"),
            "approved_by": approval_by,
        }
        db.add(
            ScoreInput(
                id=uuid4(),
                hygiene_score_id=score.id,
                sensor_reading_id=observation.id,
                contribution=Decimal(str(risk_by_id[observation.id])) if used else None,
                weight=Decimal(str(weight)) if used and weight is not None else None,
                explanation=(
                    f"Included MQ-135 relative index {observation.value}; "
                    f"normalized risk {risk_by_id[observation.id]:.3f}%; "
                    f"calibration={calibration_reference}"
                    if used
                    else "Excluded from numeric score; evidence quality is "
                    f"{observation.quality}; calibration={calibration_reference}."
                ),
            )
        )
    return score, result
