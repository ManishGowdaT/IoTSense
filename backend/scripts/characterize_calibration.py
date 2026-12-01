"""Fit an MQ-135 site calibration candidate from labeled development observations.

This command only writes a deterministic pending-review JSON candidate. It never
approves a calibration or writes to the database.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any
from uuid import UUID

FIT_METHOD = "median_of_independent_session_medians-v1"
REQUIRED_COLUMNS = {
    "observation_id",
    "observed_at",
    "site_id",
    "sensor_id",
    "sensor_key",
    "metric",
    "value",
    "unit",
    "quality",
    "source_mode",
    "split",
    "session_id",
    "independent_label",
    "reference_labeler_id",
    "dataset_version",
    "protocol_id",
}
LABELS = {"control_low", "control_high"}


def _require_text(row: dict[str, str], column: str, row_number: int) -> str:
    raw_value = row.get(column)
    if not isinstance(raw_value, str):
        raise ValueError(f"Row {row_number}: {column} must be text.")
    value = raw_value.strip()
    if not value:
        raise ValueError(f"Row {row_number}: {column} is required.")
    return value


def _median_absolute_deviation(values: list[float]) -> float:
    center = median(values)
    return median([abs(value - center) for value in values])


def characterize_rows(
    rows: list[dict[str, str]],
    *,
    dataset_sha256: str,
    min_sessions: int = 3,
) -> dict[str, Any]:
    """Return a stable candidate object; all input rows must be development evidence."""
    if min_sessions < 3:
        raise ValueError(
            "At least three independent sessions per reference condition are required."
        )
    if not rows:
        raise ValueError("The development dataset contains no observations.")
    if len(dataset_sha256) != 64 or any(
        char not in "0123456789abcdef" for char in dataset_sha256.lower()
    ):
        raise ValueError("dataset_sha256 must be a 64-character SHA-256 digest.")

    locations: set[str] = set()
    sensors: set[str] = set()
    sensor_keys: set[str] = set()
    dataset_versions: set[str] = set()
    protocols: set[str] = set()
    labels_by_session: dict[str, str] = {}
    values_by_label_session: dict[str, dict[str, list[float]]] = {
        label: defaultdict(list) for label in LABELS
    }
    labelers: dict[str, set[str]] = {label: set() for label in LABELS}
    observation_ids: set[str] = set()

    for row_number, row in enumerate(rows, start=2):
        missing = REQUIRED_COLUMNS - row.keys()
        if missing:
            raise ValueError(f"CSV is missing required columns: {', '.join(sorted(missing))}.")
        observation_id = _require_text(row, "observation_id", row_number)
        if observation_id in observation_ids:
            raise ValueError(f"Row {row_number}: duplicate observation_id {observation_id!r}.")
        observation_ids.add(observation_id)

        site_id = _require_text(row, "site_id", row_number)
        sensor_id = _require_text(row, "sensor_id", row_number)
        try:
            UUID(site_id)
            UUID(sensor_id)
        except ValueError as exc:
            raise ValueError(f"Row {row_number}: site_id and sensor_id must be UUIDs.") from exc
        locations.add(site_id)
        sensors.add(sensor_id)
        sensor_key = _require_text(row, "sensor_key", row_number)
        sensor_keys.add(sensor_key)
        dataset_versions.add(_require_text(row, "dataset_version", row_number))
        protocols.add(_require_text(row, "protocol_id", row_number))

        if (
            sensor_key != "mq135"
            or _require_text(row, "metric", row_number) != "relative_index"
            or _require_text(row, "unit", row_number) != "1"
        ):
            raise ValueError(
                f"Row {row_number}: Phase 4 requires MQ-135 relative_index values "
                "with unit 1."
            )
        if _require_text(row, "source_mode", row_number) != "live_hardware":
            raise ValueError(
                f"Row {row_number}: only live_hardware observations may be characterized."
            )
        if _require_text(row, "split", row_number) != "development":
            raise ValueError(
                f"Row {row_number}: fitting accepts development rows only; "
                "held-out labels are forbidden."
            )
        if _require_text(row, "quality", row_number) not in {"valid", "uncalibrated"}:
            raise ValueError(
                f"Row {row_number}: invalid, stale, warming-up, missing or "
                "simulated data cannot be fitted."
            )
        label = _require_text(row, "independent_label", row_number)
        if label not in LABELS:
            raise ValueError(
                f"Row {row_number}: independent_label must be control_low or control_high."
            )
        session_id = _require_text(row, "session_id", row_number)
        previous_label = labels_by_session.setdefault(session_id, label)
        if previous_label != label:
            raise ValueError(
                f"Session {session_id!r} contains both reference conditions; "
                "sessions must be independent."
            )
        observed_at = _require_text(row, "observed_at", row_number)
        try:
            timestamp = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(
                f"Row {row_number}: observed_at must be an ISO-8601 timestamp."
            ) from exc
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError(f"Row {row_number}: observed_at must include a timezone.")
        try:
            value = float(_require_text(row, "value", row_number))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Row {row_number}: value must be numeric.") from exc
        if not math.isfinite(value) or not 0 <= value <= 100:
            raise ValueError(
                f"Row {row_number}: relative_index must be finite and between 0 and 100."
            )
        labelers[label].add(_require_text(row, "reference_labeler_id", row_number))
        values_by_label_session[label][session_id].append(value)

    if len(locations) != 1 or len(sensors) != 1 or sensor_keys != {"mq135"}:
        raise ValueError(
            "Fit one MQ-135 sensor at one facility per run; mixed site/sensor input is rejected."
        )
    if len(dataset_versions) != 1 or len(protocols) != 1:
        raise ValueError("Each input file must use exactly one dataset_version and protocol_id.")

    session_medians: dict[str, dict[str, float]] = {}
    for label in sorted(LABELS):
        groups = values_by_label_session[label]
        if len(groups) < min_sessions:
            raise ValueError(
                f"{label} has {len(groups)} independent sessions; "
                f"at least {min_sessions} are required."
            )
        session_medians[label] = {
            session: median(values) for session, values in sorted(groups.items())
        }

    low_values = list(session_medians["control_low"].values())
    high_values = list(session_medians["control_high"].values())
    baseline = median(low_values)
    attention = median(high_values)
    if attention <= baseline:
        raise ValueError(
            "Observed response is not increasing from control_low to control_high; "
            "the existing MQ-135 score policy requires increasing response, "
            "so no candidate was produced."
        )

    site_id = next(iter(locations))
    sensor_id = next(iter(sensors))
    dataset_version = next(iter(dataset_versions))
    protocol_id = next(iter(protocols))
    version_material = "\n".join(
        (FIT_METHOD, site_id, sensor_id, dataset_version, protocol_id, dataset_sha256)
    )
    calibration_version = "mq135-site-" + hashlib.sha256(version_material.encode()).hexdigest()[:16]
    return {
        "calibration_version": calibration_version,
        "baseline_index": round(baseline, 6),
        "attention_index": round(attention, 6),
        "approval": {"status": "pending_review"},
        "characterization": {
            "method": FIT_METHOD,
            "site_id": site_id,
            "sensor_id": sensor_id,
            "sensor_key": "mq135",
            "dataset_version": dataset_version,
            "protocol_id": protocol_id,
            "dataset_sha256": dataset_sha256.lower(),
            "split": "development",
            "response_direction": "increasing",
            "session_counts": {label: len(session_medians[label]) for label in sorted(LABELS)},
            "observation_counts": {
                label: sum(len(values) for values in values_by_label_session[label].values())
                for label in sorted(LABELS)
            },
            "reference_labeler_counts": {label: len(labelers[label]) for label in sorted(LABELS)},
            "session_median_mad": {
                "control_low": round(_median_absolute_deviation(low_values), 6),
                "control_high": round(_median_absolute_deviation(high_values), 6),
            },
        },
    }


def characterize_file(input_path: Path, *, min_sessions: int = 3) -> dict[str, Any]:
    raw = input_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    text = raw.decode("utf-8-sig")
    reader = csv.DictReader(text.splitlines())
    if reader.fieldnames is None:
        raise ValueError("CSV header is required.")
    missing = REQUIRED_COLUMNS - set(reader.fieldnames)
    if missing:
        raise ValueError(f"CSV is missing required columns: {', '.join(sorted(missing))}.")
    return characterize_rows(list(reader), dataset_sha256=digest, min_sessions=min_sessions)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "input_csv", type=Path, help="Development-only labeled CSV; never a held-out dataset"
    )
    parser.add_argument(
        "--output", required=True, type=Path, help="New pending-review JSON candidate file"
    )
    parser.add_argument("--min-sessions", type=int, default=3)
    arguments = parser.parse_args()
    if arguments.input_csv.resolve() == arguments.output.resolve():
        parser.error("Input and output paths must differ.")
    candidate = characterize_file(arguments.input_csv, min_sessions=arguments.min_sessions)
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    with arguments.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(candidate, stream, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    print(
        f"Pending-review candidate written to {arguments.output}; "
        "no calibration was approved or applied."
    )


if __name__ == "__main__":
    main()
