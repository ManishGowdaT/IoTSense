"""Paper-aligned, validity-gated four-channel hygiene indicator (fusion-v1).

Channel anchors and score bands are review-controlled inputs. This module has
no default environmental thresholds and cannot turn simulated or incomplete
measurements into a numeric score.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from statistics import median
from typing import Literal
from uuid import UUID

from app.services.rules_v1 import ScoreBands

ENGINE_VERSION = "paper-fusion-v1"
Classification = Literal["clean", "moderate", "dirty", "unknown"]


@dataclass(frozen=True)
class ChannelSpec:
    sensor_key: str
    metric: str
    unit: str
    weight: float

    @property
    def key(self) -> str:
        return f"{self.sensor_key}.{self.metric}"


CHANNELS = (
    ChannelSpec("mq135", "relative_index", "1", 0.40),
    ChannelSpec("bme680", "gas_resistance_ohm", "Ohm", 0.30),
    ChannelSpec("bme680", "relative_humidity_pct", "%", 0.20),
    ChannelSpec("bme680", "temperature_c", "Cel", 0.10),
)
CHANNEL_BY_KEY = {channel.key: channel for channel in CHANNELS}


@dataclass(frozen=True)
class ChannelCalibration:
    sensor_id: UUID
    clean_reference: float
    concern_reference: float
    dataset_sha256: str


@dataclass(frozen=True)
class FusionConfig:
    site_id: UUID
    site_calibration_version: str
    approved_by: str
    approved_at: datetime
    channels: dict[str, ChannelCalibration]
    score_bands: ScoreBands | None
    freshness_seconds: int = 300
    min_samples_per_channel: int = 3


@dataclass(frozen=True)
class FusionObservation:
    id: UUID
    sensor_id: UUID
    sensor_key: str
    metric: str
    value: float | None
    unit: str
    quality: str
    source_mode: str
    observed_at: datetime
    metadata: dict[str, object]


@dataclass(frozen=True)
class ChannelContribution:
    key: str
    weight: float
    median_value: float
    unit: str
    normalized_risk: float
    weighted_risk: float
    sample_ids: tuple[UUID, ...]


@dataclass(frozen=True)
class FusionEvaluation:
    algorithm_version: str
    score: int | None
    classification: Classification
    quality: str
    explanation: tuple[str, ...]
    input_observation_ids: tuple[UUID, ...]
    channel_contributions: tuple[ChannelContribution, ...]
    alert: None = None


def _aware(value: datetime) -> bool:
    return value.tzinfo is not None and value.utcoffset() is not None


def _finite(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _valid_config(config: FusionConfig) -> str | None:
    if not config.site_calibration_version.strip() or not config.approved_by.strip():
        return "Site calibration is not approved and versioned."
    if not _aware(config.approved_at):
        return "Site calibration approval time must include a timezone."
    if config.freshness_seconds < 1 or config.min_samples_per_channel < 1:
        return "Freshness and minimum sample requirements must be positive."
    if not config.channels.keys() >= CHANNEL_BY_KEY.keys():
        return "Approved site calibration is missing one or more required channel anchors."
    for key, spec in CHANNEL_BY_KEY.items():
        anchor = config.channels[key]
        if (
            not _finite(anchor.clean_reference)
            or not _finite(anchor.concern_reference)
            or anchor.clean_reference == anchor.concern_reference
        ):
            return f"Calibration anchors for {key} must be finite and distinct."
        if len(anchor.dataset_sha256) != 64 or any(
            character not in "0123456789abcdef" for character in anchor.dataset_sha256.lower()
        ):
            return f"Calibration for {key} must reference a source dataset SHA-256 digest."
        if spec.key != key:
            return f"Calibration channel identity mismatch for {key}."
    return None


def _in_range(spec: ChannelSpec, value: float) -> bool:
    limits = {
        "mq135.relative_index": (0.0, 100.0),
        "bme680.gas_resistance_ohm": (0.000001, 1_000_000_000.0),
        "bme680.relative_humidity_pct": (0.0, 100.0),
        "bme680.temperature_c": (-40.0, 85.0),
    }
    low, high = limits[spec.key]
    return low <= value <= high


def evaluate_fusion(
    *,
    washroom_id: UUID,
    config: FusionConfig,
    observations: list[FusionObservation],
    now: datetime,
) -> FusionEvaluation:
    """Compute a score only when every calibrated channel has fresh valid coverage.

    Calibration anchors may be increasing or decreasing. A channel's clean
    reference maps to 0 contamination and its concern reference maps to 100.
    MQ-3 and pressure are deliberately ignored as context-only inputs.
    """
    if not _aware(now):
        raise ValueError("Evaluation time must include a timezone.")
    evaluated_at = now.astimezone(UTC)
    band_version = config.score_bands.version if config.score_bands else "no-bands"
    version_material = f"{config.site_calibration_version}:{band_version}"
    version_digest = hashlib.sha256(version_material.encode("utf-8")).hexdigest()[:16]
    version = f"{ENGINE_VERSION}:{version_digest}"
    gate = _valid_config(config)
    if gate is None and config.approved_at.astimezone(UTC) > evaluated_at:
        gate = "Site calibration approval time is in the future."
    if gate is not None:
        return FusionEvaluation(
            algorithm_version=version,
            score=None,
            classification="unknown",
            quality="uncalibrated",
            explanation=(gate,),
            input_observation_ids=(),
            channel_contributions=(),
        )

    window = timedelta(seconds=config.freshness_seconds)
    samples: dict[str, list[FusionObservation]] = {key: [] for key in CHANNEL_BY_KEY}
    excluded: dict[str, int] = {
        "simulated": 0,
        "invalid": 0,
        "stale": 0,
        "warming_up": 0,
        "uncalibrated": 0,
        "missing": 0,
        "wrong_sensor": 0,
    }
    for observation in observations:
        key = f"{observation.sensor_key}.{observation.metric}"
        spec = CHANNEL_BY_KEY.get(key)
        if spec is None:
            continue
        calibration = config.channels[key]
        if observation.sensor_id != calibration.sensor_id or observation.unit != spec.unit:
            excluded["wrong_sensor"] += 1
            continue
        if observation.source_mode != "live_hardware":
            excluded["simulated"] += 1
            continue
        if observation.quality != "valid":
            quality_key = observation.quality if observation.quality in excluded else "invalid"
            excluded[quality_key] += 1
            continue
        if observation.value is None or not _finite(observation.value):
            excluded["invalid"] += 1
            continue
        if not _aware(observation.observed_at):
            excluded["invalid"] += 1
            continue
        measured_at = observation.observed_at.astimezone(UTC)
        if measured_at > evaluated_at or evaluated_at - measured_at > window:
            excluded["stale"] += 1
            continue
        numeric = float(observation.value)
        if not _in_range(spec, numeric):
            excluded["invalid"] += 1
            continue
        if key == "bme680.gas_resistance_ohm" and (
            observation.metadata.get("gas_valid") is not True
            or observation.metadata.get("heater_stable") is not True
        ):
            excluded["invalid"] += 1
            continue
        samples[key].append(observation)

    missing = [
        key for key, values in samples.items() if len(values) < config.min_samples_per_channel
    ]
    if missing:
        reason = "Insufficient fresh valid sample coverage for: " + ", ".join(missing) + "."
        quality = next(
            (
                candidate
                for candidate in ("invalid", "stale", "warming_up", "uncalibrated", "missing")
                if excluded[candidate]
            ),
            "missing",
        )
        if excluded["simulated"]:
            reason += " Simulated observations were excluded."
        return FusionEvaluation(
            algorithm_version=version,
            score=None,
            classification="unknown",
            quality=quality,
            explanation=(reason,),
            input_observation_ids=(),
            channel_contributions=(),
        )

    contributions: list[ChannelContribution] = []
    included_ids: list[UUID] = []
    dirty_index = 0.0
    explanations = [
        f"{ENGINE_VERSION} uses 0.40 MQ-135, 0.30 BME680 gas, "
        "0.20 humidity and 0.10 temperature; MQ-3 and pressure are context only."
    ]
    for spec in CHANNELS:
        key = spec.key
        channel_samples = samples[key]
        center = median(float(item.value) for item in channel_samples if item.value is not None)
        anchors = config.channels[key]
        risk = min(
            100.0,
            max(
                0.0,
                (center - anchors.clean_reference)
                / (anchors.concern_reference - anchors.clean_reference)
                * 100.0,
            ),
        )
        weighted = spec.weight * risk
        dirty_index += weighted
        ids = tuple(item.id for item in channel_samples)
        included_ids.extend(ids)
        contributions.append(
            ChannelContribution(
                key=key,
                weight=spec.weight,
                median_value=center,
                unit=spec.unit,
                normalized_risk=risk,
                weighted_risk=weighted,
                sample_ids=ids,
            )
        )
        explanations.append(
            f"{key}: median={center:g} {spec.unit}, coverage={len(ids)}, "
            f"risk={risk:.3f}/100, weighted contribution={weighted:.3f}."
        )

    calculated_score = max(0, min(100, math.floor(100.0 - dirty_index + 0.5)))
    score: int | None = calculated_score
    classification: Classification = "unknown"
    quality = "valid"
    if config.score_bands is None:
        score = None
        quality = "uncalibrated"
        explanations.append(
            "Numeric classification is disabled until reviewed score bands are configured."
        )
    elif calculated_score >= config.score_bands.clean_min:
        classification = "clean"
    elif calculated_score >= config.score_bands.moderate_min:
        classification = "moderate"
    else:
        classification = "dirty"
    if excluded["simulated"]:
        explanations.append(f"Excluded {excluded['simulated']} simulated channel observation(s).")
    if excluded["invalid"]:
        explanations.append(f"Excluded {excluded['invalid']} invalid channel observation(s).")
    if excluded["stale"]:
        explanations.append(f"Excluded {excluded['stale']} stale or future channel observation(s).")
    if excluded["wrong_sensor"]:
        explanations.append(
            f"Excluded {excluded['wrong_sensor']} channel observation(s) "
            "with mismatched sensor identity or unit."
        )
    explanations.append(
        f"Hygiene indicator = 100 - weighted contamination index ({dirty_index:.3f}); "
        f"site calibration {config.site_calibration_version}, approved by "
        f"{config.approved_by}; score bands "
        f"{config.score_bands.version if config.score_bands else 'not configured'}."
    )
    return FusionEvaluation(
        algorithm_version=version,
        score=score,
        classification=classification,
        quality=quality,
        explanation=tuple(explanations),
        input_observation_ids=tuple(included_ids),
        channel_contributions=tuple(contributions),
    )
