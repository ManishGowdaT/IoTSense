from copy import deepcopy
from uuid import UUID, uuid4

import pytest

from scripts.characterize_calibration import characterize_rows
from scripts.configure_calibration import (
    validate_calibration,
    validate_characterization_scope,
)


def development_rows():
    """Synthetic fixtures exercise fit logic only; they are not project observations."""
    site_id = str(uuid4())
    sensor_id = str(uuid4())
    rows = []
    for label, session_values in (
        ("control_low", (10.0, 12.0, 14.0)),
        ("control_high", (50.0, 52.0, 54.0)),
    ):
        for session_number, center in enumerate(session_values, start=1):
            session_id = f"{label}-session-{session_number}"
            for sample_number, value in enumerate((center - 1, center + 1), start=1):
                rows.append(
                    {
                        "observation_id": f"{session_id}-{sample_number}",
                        "observed_at": f"2026-01-0{session_number}T10:00:0{sample_number}+00:00",
                        "site_id": site_id,
                        "sensor_id": sensor_id,
                        "sensor_key": "mq135",
                        "metric": "relative_index",
                        "value": str(value),
                        "unit": "1",
                        "quality": "uncalibrated",
                        "source_mode": "live_hardware",
                        "split": "development",
                        "session_id": session_id,
                        "independent_label": label,
                        "reference_labeler_id": f"inspector-{label}",
                        "dataset_version": "dev-2026-01-v1",
                        "protocol_id": "protocol-v1",
                    }
                )
    return rows, site_id, sensor_id


def test_fit_uses_independent_session_medians_and_emits_pending_review_candidate():
    rows, site_id, sensor_id = development_rows()
    result = characterize_rows(rows, dataset_sha256="a" * 64)
    assert result["baseline_index"] == 12
    assert result["attention_index"] == 52
    assert result["approval"] == {"status": "pending_review"}
    provenance = result["characterization"]
    assert provenance["site_id"] == site_id
    assert provenance["sensor_id"] == sensor_id
    assert provenance["response_direction"] == "increasing"
    assert provenance["session_counts"] == {"control_high": 3, "control_low": 3}
    assert provenance["dataset_sha256"] == "a" * 64


@pytest.mark.parametrize(
    "change, message",
    [
        ({"split": "held_out"}, "development rows only"),
        ({"source_mode": "simulation"}, "live_hardware"),
        ({"quality": "stale"}, "cannot be fitted"),
        ({"independent_label": "dirty"}, "control_low or control_high"),
        ({"observed_at": "2026-01-01T10:00:00"}, "include a timezone"),
    ],
)
def test_fit_rejects_non_development_or_invalid_evidence(change, message):
    rows, _, _ = development_rows()
    rows[0].update(change)
    with pytest.raises(ValueError, match=message):
        characterize_rows(rows, dataset_sha256="b" * 64)


def test_fit_rejects_mixed_site_sensor_and_reused_session_labels():
    rows, _, _ = development_rows()
    rows[-1]["site_id"] = str(uuid4())
    with pytest.raises(ValueError, match="one facility"):
        characterize_rows(rows, dataset_sha256="c" * 64)

    rows, _, _ = development_rows()
    rows[-1]["session_id"] = rows[0]["session_id"]
    with pytest.raises(ValueError, match="both reference conditions"):
        characterize_rows(rows, dataset_sha256="c" * 64)


def test_fit_requires_increasing_sensor_response_and_minimum_independent_sessions():
    rows, _, _ = development_rows()
    for row in rows:
        row["value"] = str(80 - float(row["value"]))
    with pytest.raises(ValueError, match="not increasing"):
        characterize_rows(rows, dataset_sha256="d" * 64)

    rows, _, _ = development_rows()
    rows = [row for row in rows if not row["session_id"].endswith("3")]
    with pytest.raises(ValueError, match="at least 3 are required"):
        characterize_rows(rows, dataset_sha256="d" * 64)


def test_characterized_calibration_must_be_reviewed_and_keeps_sensor_site_binding():
    rows, site_id, sensor_id = development_rows()
    candidate = characterize_rows(rows, dataset_sha256="e" * 64)
    with pytest.raises(ValueError, match="reviewed anchors"):
        validate_calibration(candidate)
    wrong_sensor = deepcopy(candidate)
    with pytest.raises(ValueError, match="different sensor or facility"):
        validate_characterization_scope(wrong_sensor, sensor_id=uuid4(), site_id=UUID(site_id))
    validate_characterization_scope(candidate, sensor_id=UUID(sensor_id), site_id=UUID(site_id))

    candidate["approval"] = {
        "status": "approved",
        "approved_by": "reviewer-example",
        "approved_at": "2026-12-01T00:00:00Z",
    }
    assert validate_calibration(candidate) == candidate
