from datetime import UTC, datetime, timedelta
from dataclasses import replace
from uuid import uuid4

from app.services.cleaning_response import (
    MQ135TrendSample,
    assess_cleaning_response_trend,
    calibration_is_approved,
)

CONFIRMED_AT = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def sample(value, offset, *, source="live_hardware", quality="valid", approved=True, unit="1"):
    return MQ135TrendSample(
        id=uuid4(),
        value=value,
        unit=unit,
        quality=quality,
        source_mode=source,
        observed_at=CONFIRMED_AT + timedelta(seconds=offset),
        calibration_approved=approved,
    )


def evaluate(samples, outcome="confirmed"):
    return assess_cleaning_response_trend(
        outcome=outcome,
        confirmed_at=CONFIRMED_AT,
        samples=samples,
    )


def test_decreasing_trend_requires_three_calibrated_live_samples_per_side():
    result = evaluate(
        [
            sample(value, offset)
            for value, offset in [(80, -30), (82, -20), (78, -10), (50, 10), (48, 20), (52, 30)]
        ]
    )
    assert result["status"] == "decreasing"
    assert result["pre_median"] == 80
    assert result["post_median"] == 50
    assert len(result["evidence_ids"]) == 6
    assert "not proof of cleaning" in result["interpretation"]


def test_missing_or_invalid_samples_keep_trend_unknown():
    result = evaluate(
        [
            sample(80, -30),
            sample(82, -20),
            sample(78, -10),
            sample(50, 10, quality="invalid"),
            sample(48, 20),
            sample(52, 30),
        ]
    )
    assert result["status"] == "unknown"
    assert result["post_sample_count"] == 2
    assert result["pre_median"] is None
    assert result["post_median"] is None


def test_different_sensors_cannot_create_a_recovery_trend():
    first, second = uuid4(), uuid4()
    samples = [
        replace(sample(80, offset), sensor_id=first) for offset in (-30, -20, -10)
    ] + [
        replace(sample(20, offset), sensor_id=second) for offset in (10, 20, 30)
    ]
    result = evaluate(samples)
    assert result["status"] == "unknown"
    assert "multiple" in result["reason"]


def test_duplicate_observation_cannot_satisfy_minimum_sample_count():
    pre = sample(80, -10)
    post = sample(20, 10)
    result = evaluate([pre] * 3 + [post] * 3)
    assert result["status"] == "unknown"
    assert result["pre_sample_count"] == 1
    assert result["post_sample_count"] == 1


def test_simulated_and_unapproved_samples_are_excluded():
    result = evaluate(
        [
            sample(80, -30),
            sample(82, -20),
            sample(78, -10),
            sample(50, 10, source="simulation"),
            sample(48, 20, approved=False),
            sample(52, 30),
        ]
    )
    assert result["status"] == "unknown"
    assert result["post_sample_count"] == 1


def test_increasing_and_unchanged_medians_are_reported_as_sensor_trends():
    increasing = evaluate(
        [
            sample(value, offset)
            for value, offset in [(20, -30), (22, -20), (18, -10), (40, 10), (42, 20), (38, 30)]
        ]
    )
    unchanged = evaluate(
        [
            sample(value, offset)
            for value, offset in [(20, -30), (22, -20), (18, -10), (19, 10), (21, 20), (20, 30)]
        ]
    )
    assert increasing["status"] == "increasing"
    assert unchanged["status"] == "unchanged"


def test_rework_does_not_produce_a_cleaning_response_trend():
    result = evaluate([sample(80, -10), sample(20, 10)], outcome="rework_required")
    assert result["status"] == "not_applicable"
    assert "evidence_ids" not in result


def test_calibration_approval_requires_version_reviewer_and_aware_timestamp():
    metadata = {
        "calibration_version": "site-v1",
        "approval": {
            "status": "approved",
            "approved_by": "reviewer",
            "approved_at": "2026-12-21T10:00:00Z",
        },
    }
    assert calibration_is_approved(metadata)
    assert not calibration_is_approved({"approval": metadata["approval"]})
    assert not calibration_is_approved(
        {
            "calibration_version": "site-v1",
            "approval": {**metadata["approval"], "approved_at": "2026-12-21T10:00:00"},
        }
    )
