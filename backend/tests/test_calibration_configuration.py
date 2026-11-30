import pytest

from scripts.configure_calibration import validate_calibration


def calibration():
    return {
        "calibration_version": "test-only-v1", "baseline_index": 10, "attention_index": 50,
        "approval": {"status": "approved", "approved_by": "test-fixture",
                     "approved_at": "2026-11-01T00:00:00Z"},
    }


def test_reviewed_calibration_is_preserved():
    value = calibration()
    assert validate_calibration(value) == value


@pytest.mark.parametrize("change", [
    {"approval": {}}, {"baseline_index": 60}, {"attention_index": True},
    {"alert_index": float("nan"), "alert_severity": "high"},
    {"alert_index": 80, "alert_severity": "unknown"},
])
def test_invalid_configuration_cannot_be_applied(change):
    value = calibration()
    value.update(change)
    with pytest.raises(ValueError):
        validate_calibration(value)
