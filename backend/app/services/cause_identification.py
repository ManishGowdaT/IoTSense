"""Conservative cause indicators with strict physical/context provenance."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

CauseKind = Literal["local_sensor", "data_quality", "external_context"]


@dataclass(frozen=True)
class CauseObservation:
    id: UUID
    sensor_key: str
    metric: str
    value: float | None
    unit: str
    quality: str
    observed_at: datetime
    calibration_metadata: dict[str, object]


@dataclass(frozen=True)
class ContextObservation:
    id: UUID
    provider: str
    scope: str
    metric: str
    value: float | None
    unit: str
    quality: str
    observed_at: datetime
    provider_interval_seconds: int


def _fresh(observed_at: datetime, now: datetime, maximum_age: timedelta) -> bool:
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        return False
    age = now - observed_at.astimezone(UTC)
    return timedelta(0) <= age <= maximum_age


def _approved_baseline(metadata: dict[str, object]) -> float | None:
    approval = metadata.get("approval")
    baseline = metadata.get("baseline_index")
    attention = metadata.get("attention_index")
    version = metadata.get("calibration_version")
    approved_at = approval.get("approved_at") if isinstance(approval, dict) else None
    approved_by = approval.get("approved_by") if isinstance(approval, dict) else None
    if (
        not isinstance(approval, dict)
        or approval.get("status") != "approved"
        or not isinstance(approved_by, str)
        or not approved_by.strip()
        or not isinstance(version, str)
        or not version.strip()
        or not isinstance(approved_at, str)
    ):
        return None
    try:
        parsed_approval = datetime.fromisoformat(approved_at.replace("Z", "+00:00"))
        base = float(baseline) if isinstance(baseline, (int, float)) and not isinstance(baseline, bool) else math.nan
        limit = float(attention) if isinstance(attention, (int, float)) and not isinstance(attention, bool) else math.nan
    except (TypeError, ValueError):
        return None
    if parsed_approval.tzinfo is None or not math.isfinite(base) or not math.isfinite(limit):
        return None
    return base if 0 <= base < limit <= 100 else None


def identify_causes(
    *,
    physical_observations: list[CauseObservation],
    external_context: list[ContextObservation],
    now: datetime | None = None,
    stale_after_seconds: int = 300,
) -> dict[str, list[dict[str, object]]]:
    """Describe supported indicators without inferring specific contaminants or cleaning.

    Outdoor modeled context is emitted in a separate list and is never used to
    confirm, rank, or explain a local sensor cause.
    """
    evaluated_at = now or datetime.now(UTC)
    if evaluated_at.tzinfo is None or evaluated_at.utcoffset() is None:
        raise ValueError("Cause evaluation time must be timezone-aware")
    if stale_after_seconds < 1:
        raise ValueError("Cause freshness window must be positive")
    window = timedelta(seconds=stale_after_seconds)
    local: list[dict[str, object]] = []
    quality_findings: list[dict[str, object]] = []
    context: list[dict[str, object]] = []

    for item in physical_observations:
        if item.sensor_key not in {"mq135", "mq3"}:
            continue
        fresh = _fresh(item.observed_at, evaluated_at, window)
        usable_number = (
            item.value is not None
            and not isinstance(item.value, bool)
            and isinstance(item.value, (int, float))
            and math.isfinite(item.value)
        )
        if not fresh or item.quality != "valid" or not usable_number:
            quality = "stale" if not fresh else (item.quality if item.quality != "valid" else "invalid")
            interpretation = {
                "stale": "Check ESP32 connectivity and wait for a fresh reading.",
                "uncalibrated": "The relative response is available; collect and review site calibration.",
                "missing": "Check sensor connectivity and firmware diagnostics.",
                "invalid": "Inspect the raw signal and measurement validity.",
                "warming_up": "Wait for sensor stabilization before interpreting the signal.",
            }.get(quality, "Inspect the sensor quality state.")
            quality_findings.append({
                "kind": "data_quality",
                "key": f"{item.sensor_key}_evidence_{quality}",
                "label": f"{item.sensor_key.upper()} evidence is not currently usable",
                "source": "physical_esp32",
                "quality": quality,
                "interpretation": interpretation,
                "evidence_ids": [str(item.id)],
                "observed_at": item.observed_at,
            })
            continue

        if item.sensor_key == "mq135" and item.metric == "relative_index" and item.unit == "1":
            baseline = _approved_baseline(item.calibration_metadata)
            if baseline is None or not 0 <= item.value <= 100:
                quality_findings.append({
                    "kind": "data_quality",
                    "key": "mq135_uncalibrated",
                    "label": "MQ-135 relative response has no approved site calibration",
                    "source": "physical_esp32",
                    "quality": "uncalibrated",
                    "evidence_ids": [str(item.id)],
                    "observed_at": item.observed_at,
                })
                continue
            direction = "above" if item.value > baseline else "at_or_below"
            local.append({
                "kind": "local_sensor",
                "key": f"mq135_relative_index_{direction}_baseline",
                "label": (
                    "MQ-135 relative response is above its approved baseline"
                    if direction == "above"
                    else "MQ-135 relative response is at or below its approved baseline"
                ),
                "interpretation": (
                    "Sensor indicator only; it does not identify a gas, odor source, "
                    "or hygiene condition."
                ),
                "source": "physical_esp32",
                "quality": "valid",
                "evidence_ids": [str(item.id)],
                "observed_at": item.observed_at,
            })
        elif item.sensor_key == "mq3":
            quality_findings.append({
                "kind": "data_quality",
                "key": "mq3_unvalidated_response",
                "label": (
                    "MQ-3 response is present but has no validated cleaning-agent "
                    "interpretation"
                ),
                "source": "physical_esp32",
                "quality": "uncalibrated",
                "evidence_ids": [str(item.id)],
                "observed_at": item.observed_at,
            })

    for item in external_context:
        context_window = timedelta(seconds=max(900, item.provider_interval_seconds * 2))
        fresh = _fresh(item.observed_at, evaluated_at, context_window)
        if item.scope != "modeled_outdoor_facility_context":
            continue
        if (
            item.quality not in {"valid", "stale"}
            or not isinstance(item.value, (int, float))
            or isinstance(item.value, bool)
            or not math.isfinite(item.value)
        ):
            continue
        context.append({
            "kind": "external_context",
            "key": f"{item.provider}_{item.metric}",
            "label": f"Modeled outdoor context · {item.metric.replace('_', ' ')}",
            "value": item.value,
            "unit": item.unit,
            "source": item.provider,
            "scope": item.scope,
            "quality": "valid" if fresh and item.quality == "valid" else "stale",
            "evidence_ids": [str(item.id)],
            "observed_at": item.observed_at,
            "interpretation": (
                "Facility-level outdoor model context only; not evidence of indoor "
                "washroom conditions or cause."
            ),
        })

    # ADC and relative-index observations may report the same quality issue.
    # Preserve all evidence IDs while presenting one finding per sensor and state.
    merged_quality: dict[str, dict[str, object]] = {}
    for finding in quality_findings:
        key = str(finding["key"])
        previous = merged_quality.get(key)
        if previous is None:
            merged_quality[key] = finding
        else:
            previous["evidence_ids"] = list(dict.fromkeys([
                *previous["evidence_ids"], *finding["evidence_ids"],
            ]))
            previous_time = previous["observed_at"]
            finding_time = finding["observed_at"]
            if (
                isinstance(previous_time, datetime) and previous_time.utcoffset() is not None
                and isinstance(finding_time, datetime) and finding_time.utcoffset() is not None
            ):
                previous["observed_at"] = max(previous_time, finding_time)
    return {
        "local_indicators": local,
        "data_quality": list(merged_quality.values()),
        "external_context": context,
    }
