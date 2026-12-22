"""MQ-135 response trends around independent cleaning inspections."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from statistics import median
from typing import Literal
from uuid import UUID

TrendStatus = Literal["unknown", "not_applicable", "decreasing", "unchanged", "increasing"]
WINDOW_SECONDS = 300
MIN_SAMPLES_PER_SIDE = 3


@dataclass(frozen=True)
class MQ135TrendSample:
    id: UUID
    value: float | None
    unit: str
    quality: str
    source_mode: str
    observed_at: datetime
    calibration_approved: bool
    sensor_id: UUID | None = None


def calibration_is_approved(metadata: object) -> bool:
    if not isinstance(metadata, dict):
        return False
    approval = metadata.get("approval")
    if (
        not isinstance(approval, dict)
        or approval.get("status") != "approved"
        or not isinstance(approval.get("approved_by"), str)
        or not approval["approved_by"].strip()
        or not isinstance(metadata.get("calibration_version"), str)
        or not metadata["calibration_version"].strip()
        or not isinstance(approval.get("approved_at"), str)
    ):
        return False
    try:
        approved_at = datetime.fromisoformat(approval["approved_at"].replace("Z", "+00:00"))
    except ValueError:
        return False
    return approved_at.tzinfo is not None and approved_at.utcoffset() is not None


def assess_cleaning_response_trend(
    *,
    outcome: str,
    confirmed_at: datetime,
    samples: list[MQ135TrendSample],
) -> dict[str, object]:
    """Compare calibrated live MQ-135 relative-index medians around confirmation.

    This describes a sensor trend only. It cannot confirm cleaning and does not
    substitute for an independent inspection or a hygiene classification.
    """
    if confirmed_at.tzinfo is None or confirmed_at.utcoffset() is None:
        raise ValueError("Cleaning confirmation time must be timezone-aware")
    if outcome != "confirmed":
        return {
            "status": "not_applicable",
            "reason": "Independent inspection did not confirm the cleaning task.",
            "pre_sample_count": 0,
            "post_sample_count": 0,
            "pre_median": None,
            "post_median": None,
            "interpretation": "No cleaning response trend is inferred.",
        }

    confirmed_utc = confirmed_at.astimezone(UTC)
    start = confirmed_utc - timedelta(seconds=WINDOW_SECONDS)
    end = confirmed_utc + timedelta(seconds=WINDOW_SECONDS)
    before: list[MQ135TrendSample] = []
    after: list[MQ135TrendSample] = []
    seen: set[UUID] = set()
    for sample in samples:
        if (
            sample.source_mode != "live_hardware"
            or sample.quality != "valid"
            or sample.unit != "1"
            or not sample.calibration_approved
            or sample.value is None
            or isinstance(sample.value, bool)
            or not isinstance(sample.value, (int, float))
            or not math.isfinite(sample.value)
            or not 0 <= sample.value <= 100
            or sample.observed_at.tzinfo is None
            or sample.observed_at.utcoffset() is None
        ):
            continue
        observed_at = sample.observed_at.astimezone(UTC)
        if observed_at < start or observed_at > end:
            continue
        if sample.id in seen:
            continue
        seen.add(sample.id)
        (before if observed_at < confirmed_utc else after).append(sample)

    result: dict[str, object] = {
        "status": "unknown",
        "reason": (
            "Insufficient fresh, valid, calibrated physical MQ-135 samples around "
            "confirmation."
        ),
        "pre_sample_count": len(before),
        "post_sample_count": len(after),
        "pre_median": None,
        "post_median": None,
        "interpretation": "An MQ-135 trend is not proof of cleaning or cleanliness.",
        "evidence_ids": [str(item.id) for item in [*before, *after]],
    }
    if len(before) < MIN_SAMPLES_PER_SIDE or len(after) < MIN_SAMPLES_PER_SIDE:
        return result
    if len({sample.sensor_id for sample in [*before, *after]}) != 1:
        result["reason"] = "The reference window contains multiple MQ-135 sensors; a comparable single-sensor trend is unavailable."
        return result

    pre_median = float(median(sample.value for sample in before if sample.value is not None))
    post_median = float(median(sample.value for sample in after if sample.value is not None))
    status: TrendStatus = (
        "decreasing"
        if post_median < pre_median
        else "increasing"
        if post_median > pre_median
        else "unchanged"
    )
    result.update(
        {
            "status": status,
            "reason": (
                "Compared medians of valid calibrated physical MQ-135 relative-index "
                "samples."
            ),
            "pre_median": pre_median,
            "post_median": post_median,
            "interpretation": (
                f"MQ-135 relative response {status} across the independent inspection window; "
                "this is sensor trend evidence only, not proof of cleaning."
            ),
        }
    )
    return result
