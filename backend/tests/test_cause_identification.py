from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.services.cause_identification import (
    CauseObservation,
    ContextObservation,
    identify_causes,
)

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def physical(sensor: str, metric: str, value: float, *, calibration=None, age=0, quality="valid"):
    return CauseObservation(
        id=uuid4(),
        sensor_key=sensor,
        metric=metric,
        value=value,
        unit="1" if metric == "relative_index" else "count",
        quality=quality,
        observed_at=NOW - timedelta(seconds=age),
        calibration_metadata=calibration or {},
    )


def context(metric="us_aqi", *, value=91, scope="modeled_outdoor_facility_context", age=0):
    return ContextObservation(
        id=uuid4(),
        provider="open_meteo_air_quality",
        scope=scope,
        metric=metric,
        value=value,
        unit="AQI",
        quality="valid",
        observed_at=NOW - timedelta(seconds=age),
        provider_interval_seconds=3600,
    )


def test_uncalibrated_mq135_and_mq3_are_not_specific_contamination_or_cleaning_causes():
    result = identify_causes(
        physical_observations=[
            physical("mq135", "relative_index", 99),
            physical("mq3", "analog_raw", 4095),
        ],
        external_context=[],
        now=NOW,
    )
    assert result["local_indicators"] == []
    assert {item["key"] for item in result["data_quality"]} == {
        "mq135_uncalibrated",
        "mq3_unvalidated_response",
    }
    assert "cleaning-agent interpretation" in result["data_quality"][1]["label"]


def test_approved_mq135_baseline_emits_only_a_local_sensor_indicator():
    calibration = {
        "calibration_version": "site-v1",
        "baseline_index": 20,
        "attention_index": 60,
        "approval": {
            "status": "approved",
            "approved_by": "reviewer",
            "approved_at": "2026-12-20T10:00:00Z",
        },
    }
    result = identify_causes(
        physical_observations=[physical("mq135", "relative_index", 35, calibration=calibration)],
        external_context=[],
        now=NOW,
    )
    assert result["local_indicators"][0]["key"] == "mq135_relative_index_above_baseline"
    assert "does not identify a gas" in result["local_indicators"][0]["interpretation"]


def test_external_context_is_separate_and_cannot_create_local_cause():
    result = identify_causes(
        physical_observations=[],
        external_context=[context()],
        now=NOW,
    )
    assert result["local_indicators"] == []
    assert result["data_quality"] == []
    item = result["external_context"][0]
    assert item["source"] == "open_meteo_air_quality"
    assert item["scope"] == "modeled_outdoor_facility_context"
    assert "not evidence of indoor" in item["interpretation"]


def test_stale_or_wrong_scope_context_is_not_presented_as_current_context():
    stale = context(age=7201)
    wrong_scope = context(metric="temperature_2m", scope="indoor_washroom")
    result = identify_causes(
        physical_observations=[],
        external_context=[stale, wrong_scope],
        now=NOW,
    )
    assert len(result["external_context"]) == 1
    assert result["external_context"][0]["quality"] == "stale"
    assert result["external_context"][0]["evidence_ids"] == [str(stale.id)]


def test_invalid_and_stale_physical_observations_are_quality_findings_only():
    result = identify_causes(
        physical_observations=[
            physical("mq135", "relative_index", 50, age=301),
            physical("mq3", "analog_raw", 500, quality="invalid"),
        ],
        external_context=[],
        now=NOW,
    )
    assert result["local_indicators"] == []
    assert {item["quality"] for item in result["data_quality"]} == {"stale", "invalid"}


def test_duplicate_quality_findings_preserve_both_evidence_ids():
    raw = physical("mq135", "analog_raw", 2200, quality="uncalibrated")
    index = physical("mq135", "relative_index", 54, quality="uncalibrated")
    result = identify_causes(physical_observations=[raw, index], external_context=[], now=NOW)
    assert len(result["data_quality"]) == 1
    finding = result["data_quality"][0]
    assert finding["evidence_ids"] == [str(raw.id), str(index.id)]
    assert "site calibration" in finding["interpretation"]


def test_nonfinite_context_and_physical_values_are_not_valid_evidence():
    result = identify_causes(
        physical_observations=[physical("mq135", "relative_index", float("nan"))],
        external_context=[context(value=float("inf"))],
        now=NOW,
    )
    assert result["external_context"] == []
    assert result["local_indicators"] == []
    assert result["data_quality"][0]["quality"] == "invalid"
