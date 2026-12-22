"""Validate Phase 12 evaluation bundle structure, provenance tags, and file digests.

This command validates packaging integrity only. It cannot establish that protocol
approval, assessor independence/blinding, physical sensor provenance, or research
conclusions are true.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
import zipfile
import zlib
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "docs/phase-12/templates/evaluation-manifest.schema.json"
METRICS_SCHEMA_PATH = REPO_ROOT / "docs/phase-12/templates/evaluation-metrics.schema.json"
HASH_PATTERN = re.compile(r"^[0-9a-fA-F]{64}$")
EXPECTED_ARTIFACTS = {
    "predictions_sha256": "predictions.csv",
    "metrics_sha256": "metrics.json",
    "report_sha256": "report.md",
}
PHYSICAL_RECORDS = {"sensor_reading", "hygiene_score"}
HUMAN_RECORDS = {"research_inspection", "cleaning_confirmation"}
MAX_EXPORT_CSV_BYTES = 32_000_000
MAX_EXPORT_ROWS = 50_000
MAX_BUNDLE_FILES = 10_000
MAX_CHECKSUM_FILE_BYTES = 2_000_000
EXPORT_COLUMNS = [
    "record_type",
    "record_id",
    "washroom_id",
    "observed_at_utc",
    "source_mode",
    "quality",
    "sensor_key",
    "metric",
    "value",
    "unit",
    "algorithm_version",
    "classification",
    "protocol_version",
    "inspection_label",
    "blinding_status",
]


class BundleError(ValueError):
    """Raised when a bundle fails a structural or digest check."""


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"Non-standard JSON constant is not allowed: {value}")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _aware_datetime(value: str, description: str) -> datetime:
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise BundleError(f"Invalid {description} timestamp.") from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise BundleError(f"{description.capitalize()} timestamp has no timezone.")
    return result.astimezone(UTC)


def _bundle_file(root: Path, relative: str) -> Path:
    if not isinstance(relative, str) or not relative or "\\" in relative or "\0" in relative:
        raise BundleError(f"Invalid bundle-relative path: {relative!r}")
    candidate_path = PurePosixPath(relative)
    windows_path = PureWindowsPath(relative)
    if (
        candidate_path.is_absolute()
        or windows_path.is_absolute()
        or windows_path.drive
        or ":" in relative
        or ".." in candidate_path.parts
    ):
        raise BundleError(f"Unsafe bundle-relative path: {relative!r}")
    target = root.joinpath(*candidate_path.parts)
    try:
        resolved = target.resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as exc:
        raise BundleError(f"Could not safely resolve bundle path: {relative}") from exc
    if not resolved.is_relative_to(root):
        raise BundleError(f"Bundle path escapes the run directory: {relative}")
    cursor = target
    while cursor != root:
        if cursor.is_symlink():
            raise BundleError(f"Symlinks are not allowed in a bundle: {relative}")
        cursor = cursor.parent
    if not resolved.is_file():
        raise BundleError(f"Required bundle file is missing: {relative}")
    return resolved


def _validate_schema(manifest: dict[str, Any]) -> None:
    try:
        from jsonschema import Draft202012Validator, FormatChecker
    except ImportError as exc:
        raise BundleError(
            "Install the backend development dependencies first: "
            'python -m pip install -e ".[dev]" (run from backend/).'
        ) from exc
    try:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
    except Exception as exc:
        raise BundleError(f"Could not load the manifest schema: {exc}") from exc
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(
        validator.iter_errors(manifest),
        key=lambda error: tuple(str(part) for part in error.absolute_path),
    )
    if errors:
        details = "; ".join(
            f"{'/'.join(str(part) for part in error.absolute_path) or '<root>'}: {error.message}"
            for error in errors[:12]
        )
        if len(errors) > 12:
            details += f"; and {len(errors) - 12} more schema error(s)"
        raise BundleError(f"Manifest does not satisfy the completed-run schema: {details}")


def _check_contract_files() -> None:
    try:
        from jsonschema import Draft202012Validator, FormatChecker

        manifest_schema = json.loads(
            SCHEMA_PATH.read_text(encoding="utf-8"),
            parse_constant=_reject_json_constant,
        )
        metrics_schema = json.loads(
            METRICS_SCHEMA_PATH.read_text(encoding="utf-8"),
            parse_constant=_reject_json_constant,
        )
        template_path = REPO_ROOT / "docs/phase-12/templates/evaluation-manifest.template.json"
        template = json.loads(
            template_path.read_text(encoding="utf-8"),
            parse_constant=_reject_json_constant,
        )
        Draft202012Validator.check_schema(manifest_schema)
        Draft202012Validator.check_schema(metrics_schema)
    except ImportError as exc:
        raise BundleError(
            "Install the backend development dependencies first: "
            'python -m pip install -e ".[dev]" (run from backend/).'
        ) from exc
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise BundleError(f"Could not load the Phase 12 contract files: {exc}") from exc
    except Exception as exc:
        raise BundleError(f"Phase 12 JSON Schema is invalid: {exc}") from exc

    errors = list(
        Draft202012Validator(
            manifest_schema, format_checker=FormatChecker()
        ).iter_errors(template)
    )
    if not errors:
        raise BundleError("The blank manifest template unexpectedly validates as a completed run.")
    print(
        "Phase 12 schemas are valid; the blank manifest is correctly rejected "
        f"({len(errors)} incomplete-field errors)."
    )


def _verify_checksum_file(root: Path) -> set[str]:
    checksum_path = _bundle_file(root, "checksums.sha256")
    if checksum_path.stat().st_size > MAX_CHECKSUM_FILE_BYTES:
        raise BundleError("checksums.sha256 exceeds the 2 MB safety limit.")
    expected: dict[str, str] = {}
    for line_number, line in enumerate(checksum_path.read_text(encoding="utf-8").splitlines(), 1):
        if not line:
            continue
        try:
            digest, relative = line.split("  ", 1)
        except ValueError as exc:
            raise BundleError(f"Invalid checksums.sha256 line {line_number}.") from exc
        if not HASH_PATTERN.fullmatch(digest):
            raise BundleError(f"Invalid SHA-256 on checksums.sha256 line {line_number}.")
        _bundle_file(root, relative)
        if relative == "checksums.sha256" or relative in expected:
            raise BundleError(f"Duplicate or recursive checksum entry: {relative}")
        expected[relative] = digest.lower()

    actual_files = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and path.name != "checksums.sha256"
    }
    if len(actual_files) > MAX_BUNDLE_FILES:
        raise BundleError("Bundle exceeds the 10,000-file safety limit.")
    if set(expected) != actual_files:
        missing = sorted(actual_files - set(expected))
        extra = sorted(set(expected) - actual_files)
        raise BundleError(f"Checksum inventory mismatch; missing={missing}, extra={extra}")
    for relative, digest in expected.items():
        if _sha256(_bundle_file(root, relative)) != digest:
            raise BundleError(f"Checksum mismatch: {relative}")
    return actual_files


def _verify_research_export(
    archive_path: Path, source_dataset: dict[str, Any]
) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    if not archive_path.is_file():
        raise BundleError("The source research export archive does not exist.")
    if _sha256(archive_path) != source_dataset["sha256"].lower():
        raise BundleError("Source research export SHA-256 does not match the manifest.")
    try:
        with zipfile.ZipFile(archive_path) as archive:
            names = archive.namelist()
            if len(names) != 2 or set(names) != {"data.csv", "manifest.json"}:
                raise BundleError("Source export must contain exactly data.csv and manifest.json.")
            csv_info = archive.getinfo("data.csv")
            manifest_info = archive.getinfo("manifest.json")
            if csv_info.file_size > MAX_EXPORT_CSV_BYTES:
                raise BundleError("Source export CSV exceeds the 32 MB safety limit.")
            if manifest_info.file_size > 1_000_000:
                raise BundleError("Source export manifest exceeds the 1 MB safety limit.")
            csv_bytes = archive.read("data.csv")
            export_manifest_bytes = archive.read("manifest.json")
        export_manifest = json.loads(
            export_manifest_bytes, parse_constant=_reject_json_constant
        )
    except (
        OSError,
        RuntimeError,
        zlib.error,
        zipfile.BadZipFile,
        KeyError,
        json.JSONDecodeError,
    ) as exc:
        raise BundleError(f"Could not read the source research export: {exc}") from exc
    if not isinstance(export_manifest, dict):
        raise BundleError("Source export manifest root must be an object.")
    export_start = _aware_datetime(export_manifest.get("from_utc"), "export start")
    export_end = _aware_datetime(export_manifest.get("to_utc_exclusive"), "export end")
    declared_start = _aware_datetime(source_dataset["collection_start_utc"], "collection start")
    declared_end = _aware_datetime(source_dataset["collection_end_utc"], "collection end")
    if export_start >= export_end or declared_start != export_start or declared_end != export_end:
        raise BundleError("Source dataset collection interval disagrees with the export manifest.")
    if hashlib.sha256(csv_bytes).hexdigest() != export_manifest.get("csv_sha256"):
        raise BundleError("The source export's CSV digest does not match its manifest.")
    if export_manifest.get("source_modes") != ["live_hardware"]:
        raise BundleError("Source export is not restricted to live_hardware records.")

    try:
        text = csv_bytes.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text, newline=""))
        if reader.fieldnames != EXPORT_COLUMNS:
            raise BundleError(
                "Source export CSV columns do not match the research-export contract."
            )
        rows = list(reader)
    except (UnicodeDecodeError, csv.Error) as exc:
        raise BundleError(f"Source export CSV is invalid: {exc}") from exc
    declared_rows = export_manifest.get("record_count")
    if (
        not rows
        or len(rows) > MAX_EXPORT_ROWS
        or type(declared_rows) is not int
        or len(rows) != declared_rows
    ):
        raise BundleError("Source export is empty or its row count disagrees with its manifest.")
    types_seen: set[str] = set()
    labels_seen: set[str] = set()
    counts_by_type: dict[str, int] = {}
    seen_records: set[tuple[str, str]] = set()
    sensor_records: dict[str, dict[str, str]] = {}
    inspection_records: dict[str, dict[str, str]] = {}
    for number, row in enumerate(rows, 2):
        if None in row or any(value is None for value in row.values()):
            raise BundleError(f"Row {number} has the wrong number of CSV fields.")
        record_type = row.get("record_type", "")
        source_mode = row.get("source_mode", "")
        if record_type in PHYSICAL_RECORDS and source_mode != "live_hardware":
            raise BundleError(f"Row {number} contains a non-physical sensor/score source.")
        if record_type in HUMAN_RECORDS and source_mode not in {
            "independent_human_inspection",
            "independent_operational_inspection",
        }:
            raise BundleError(f"Row {number} has an unexpected human record source.")
        if record_type not in PHYSICAL_RECORDS | HUMAN_RECORDS:
            raise BundleError(f"Row {number} has an unsupported record type: {record_type!r}")
        if not row.get("record_id") or not row.get("washroom_id") or not row.get("observed_at_utc"):
            raise BundleError(f"Row {number} is missing record identity/time fields.")
        observed_at = _aware_datetime(row["observed_at_utc"], f"row {number} observation")
        if observed_at < export_start or observed_at >= export_end:
            raise BundleError(f"Row {number} timestamp falls outside the exported interval.")
        record_identity = (record_type, row["record_id"])
        if record_identity in seen_records:
            raise BundleError(f"Row {number} duplicates a record identity.")
        seen_records.add(record_identity)
        types_seen.add(record_type)
        counts_by_type[record_type] = counts_by_type.get(record_type, 0) + 1
        if record_type == "sensor_reading":
            sensor_records[row["record_id"]] = row
        if record_type == "research_inspection":
            labels_seen.add(row.get("inspection_label", ""))
            inspection_records[row["record_id"]] = row

    if "sensor_reading" not in types_seen or "research_inspection" not in types_seen:
        raise BundleError(
            "Source export must include raw physical sensor readings and "
            "independent research labels."
        )
    if not labels_seen or not labels_seen <= {"clean", "moderate", "dirty"}:
        raise BundleError("Research inspections are missing or contain unsupported labels.")
    if counts_by_type != export_manifest.get("record_counts_by_type"):
        raise BundleError("Source export record counts by type disagree with its manifest.")
    return sensor_records, inspection_records


def _verify_split_and_predictions(
    root: Path,
    manifest: dict[str, Any],
    sensor_records: dict[str, dict[str, str]],
    inspection_records: dict[str, dict[str, str]],
) -> None:
    split_path = _bundle_file(root, "split/assignments.csv")
    with split_path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["group_id", "partition"]:
            raise BundleError("split/assignments.csv must have group_id,partition columns.")
        assignments: dict[str, str] = {}
        for line_number, row in enumerate(reader, 2):
            group_id = (row.get("group_id") or "").strip()
            partition = (row.get("partition") or "").strip()
            if not group_id or partition not in {"development", "held_out"}:
                raise BundleError(f"Invalid split assignment on row {line_number}.")
            if group_id in assignments:
                raise BundleError(f"Duplicate split group on row {line_number}.")
            assignments[group_id] = partition
    if set(assignments.values()) != {"development", "held_out"}:
        raise BundleError("Split assignments must include development and held_out groups.")

    predictions_path = _bundle_file(root, "predictions.csv")
    required_columns = [
        "evaluation_unit_id",
        "group_id",
        "model_key",
        "independent_label",
        "prediction",
        "unavailable_reason",
        "model_source_revision",
        "inspection_record_id",
        "sensor_record_ids_json",
    ]
    evaluation_models: dict[str, set[str]] = {}
    evaluation_groups: dict[str, str] = {}
    seen_pairs: set[tuple[str, str]] = set()
    scored_counts = {key: 0 for key in ("M1", "M2", "M3", "M4")}
    allowed_labels = {"clean", "moderate", "dirty"}
    with predictions_path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != required_columns:
            raise BundleError("predictions.csv columns do not match the documented bundle format.")
        for line_number, row in enumerate(reader, 2):
            unit_id = (row.get("evaluation_unit_id") or "").strip()
            inspection_id = (row.get("inspection_record_id") or "").strip()
            group_id = (row.get("group_id") or "").strip()
            model_key = (row.get("model_key") or "").strip()
            if not unit_id or unit_id != inspection_id or model_key not in scored_counts:
                raise BundleError(
                    f"Invalid unit, inspection, or model key on predictions row {line_number}."
                )
            if assignments.get(group_id) != "held_out":
                raise BundleError(
                    f"Predictions row {line_number} is not assigned to a held-out group."
                )
            inspection = inspection_records.get(inspection_id)
            if inspection is None:
                raise BundleError(
                    f"Predictions row {line_number} references no exported inspection."
                )
            label = (row.get("independent_label") or "").strip()
            if label not in allowed_labels or label != inspection.get("inspection_label"):
                raise BundleError(
                    f"Predictions row {line_number} label disagrees with the source inspection."
                )
            if (
                not row.get("model_source_revision")
                or row["model_source_revision"] != manifest["models"][model_key]["source_revision"]
            ):
                raise BundleError(
                    f"Predictions row {line_number} model version is not the frozen version."
                )
            try:
                sensor_ids = json.loads(row.get("sensor_record_ids_json") or "")
            except json.JSONDecodeError as exc:
                raise BundleError(
                    f"Invalid sensor-record list on predictions row {line_number}."
                ) from exc
            if (
                not isinstance(sensor_ids, list)
                or not sensor_ids
                or any(not isinstance(sensor_id, str) for sensor_id in sensor_ids)
                or len(sensor_ids) != len(set(sensor_ids))
            ):
                raise BundleError(f"Invalid sensor-record list on predictions row {line_number}.")
            if any(
                sensor_id not in sensor_records
                or sensor_records[sensor_id].get("washroom_id") != inspection.get("washroom_id")
                for sensor_id in sensor_ids
            ):
                raise BundleError(
                    f"Predictions row {line_number} references unrelated sensor readings."
                )

            prediction = (row.get("prediction") or "").strip()
            unavailable_reason = (row.get("unavailable_reason") or "").strip()
            if bool(prediction) == bool(unavailable_reason):
                raise BundleError(
                    f"Predictions row {line_number} needs exactly one prediction or "
                    "unavailable reason."
                )
            if prediction:
                if prediction not in allowed_labels:
                    raise BundleError(f"Invalid prediction class on row {line_number}.")
                scored_counts[model_key] += 1

            pair = (unit_id, model_key)
            if pair in seen_pairs:
                raise BundleError(
                    f"Duplicate evaluation-unit/model row on predictions row {line_number}."
                )
            seen_pairs.add(pair)
            evaluation_models.setdefault(unit_id, set()).add(model_key)
            prior_group = evaluation_groups.setdefault(unit_id, group_id)
            if prior_group != group_id:
                raise BundleError(f"Evaluation unit {unit_id} maps to multiple split groups.")

    if not evaluation_models:
        raise BundleError("predictions.csv contains no held-out evaluation rows.")
    if any(models != set(scored_counts) for models in evaluation_models.values()):
        raise BundleError(
            "Every held-out evaluation unit must include one row for each M1–M4 model."
        )
    denominators = manifest["denominators"]
    if len(evaluation_models) != denominators["matched_labels"]:
        raise BundleError("Matched-label denominator disagrees with predictions.csv.")
    if scored_counts != denominators["scored_by_model"]:
        raise BundleError("Per-model scored denominators disagree with predictions.csv.")


def _verify_metrics(root: Path, manifest: dict[str, Any]) -> None:
    try:
        metrics = json.loads(
            _bundle_file(root, "metrics.json").read_text(encoding="utf-8"),
            parse_constant=_reject_json_constant,
        )
        schema = json.loads(
            METRICS_SCHEMA_PATH.read_text(encoding="utf-8"),
            parse_constant=_reject_json_constant,
        )
        from jsonschema import Draft202012Validator, FormatChecker

        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        errors = list(validator.iter_errors(metrics))
    except ImportError as exc:
        raise BundleError(
            "Install the backend development dependencies first: "
            'python -m pip install -e ".[dev]" (run from backend/).'
        ) from exc
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise BundleError(f"Could not parse the metrics artifact/schema: {exc}") from exc
    except Exception as exc:
        raise BundleError(f"Could not validate the metrics artifact/schema: {exc}") from exc
    if errors:
        details = "; ".join(error.message for error in errors[:10])
        raise BundleError(f"metrics.json does not satisfy its schema: {details}")
    if not isinstance(metrics, dict):
        raise BundleError("metrics.json root must be an object.")
    analysis = manifest["analysis"]
    denominators = manifest["denominators"]
    if metrics["primary_endpoint"] != analysis["primary_endpoint"]:
        raise BundleError("Metrics primary endpoint differs from the approved manifest.")
    if metrics["metric_names"] != analysis["metrics"]:
        raise BundleError("Metric names/order differ from the frozen manifest.")
    if metrics["matched_labels"] != denominators["matched_labels"]:
        raise BundleError("Metrics matched-label denominator disagrees with the manifest.")
    for model_key, summary in metrics["models"].items():
        eligible = denominators["matched_labels"]
        scored = denominators["scored_by_model"][model_key]
        if summary["eligible_denominator"] != eligible:
            raise BundleError(f"{model_key} eligible denominator disagrees with the manifest.")
        if summary["scored_denominator"] != scored:
            raise BundleError(f"{model_key} scored denominator disagrees with predictions.")
        if set(summary["metrics"]) != set(analysis["metrics"]):
            raise BundleError(f"{model_key} metric names differ from the frozen analysis plan.")
        expected_coverage = scored / eligible
        if abs(summary["coverage"] - expected_coverage) > 1e-12:
            raise BundleError(f"{model_key} coverage does not match its denominators.")


def validate_bundle(bundle_dir: Path, source_archive: Path) -> None:
    root = bundle_dir.resolve(strict=True)
    if not root.is_dir():
        raise BundleError("Bundle path must be a directory.")
    manifest_path = _bundle_file(root, "manifest.json")
    try:
        manifest = json.loads(
            manifest_path.read_text(encoding="utf-8"),
            parse_constant=_reject_json_constant,
        )
    except json.JSONDecodeError as exc:
        raise BundleError(f"manifest.json is not valid JSON: {exc}") from exc
    if not isinstance(manifest, dict):
        raise BundleError("manifest.json root must be an object.")
    _validate_schema(manifest)

    referenced: dict[str, str] = {
        "protocol.sha256": manifest["protocol"]["sha256"],
        "split.assignment_sha256": manifest["split"]["assignment_sha256"],
        "analysis.environment_lock_sha256": manifest["analysis"]["environment_lock_sha256"],
        **manifest["artifacts"],
    }
    file_paths = {
        "protocol.sha256": manifest["protocol"]["artifact_path"],
        "split.assignment_sha256": "split/assignments.csv",
        "analysis.environment_lock_sha256": manifest["analysis"]["environment_lock_path"],
        **EXPECTED_ARTIFACTS,
    }
    for model_key, model in manifest["models"].items():
        digest_key = f"{model_key}.configuration_sha256"
        referenced[digest_key] = model["configuration_sha256"]
        file_paths[digest_key] = model["configuration_path"]
    referenced_paths = list(file_paths.values())
    if len(referenced_paths) != len(set(referenced_paths)):
        raise BundleError("Each manifest digest must reference a distinct bundle file.")
    if {"manifest.json", "checksums.sha256"} & set(referenced_paths):
        raise BundleError("Manifest digests cannot recursively reference manifest/checksum files.")
    for key, relative in file_paths.items():
        path = _bundle_file(root, relative)
        if _sha256(path) != referenced[key].lower():
            raise BundleError(f"Manifest digest mismatch for {relative}.")

    _verify_checksum_file(root)
    if source_archive.name != manifest["source_dataset"]["archive_name"]:
        raise BundleError("Source archive filename does not match the manifest.")
    sensor_records, inspection_records = _verify_research_export(
        source_archive, manifest["source_dataset"]
    )
    _verify_split_and_predictions(root, manifest, sensor_records, inspection_records)
    _verify_metrics(root, manifest)

    denominators = manifest["denominators"]
    if denominators["eligible"] > denominators["collected"]:
        raise BundleError("Eligible denominator cannot exceed collected records.")
    if denominators["matched_labels"] > denominators["eligible"]:
        raise BundleError("Matched-label denominator cannot exceed eligible records.")
    if any(
        count > denominators["matched_labels"] for count in denominators["scored_by_model"].values()
    ):
        raise BundleError("A model's scored denominator cannot exceed matched labels.")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check Phase 12 evaluation bundle schema, hashes, and source tags."
    )
    parser.add_argument(
        "bundle_dir",
        type=Path,
        nargs="?",
        help="Completed immutable evaluation bundle directory",
    )
    parser.add_argument(
        "--source-archive",
        type=Path,
        help="Access-controlled research ZIP export",
    )
    parser.add_argument(
        "--check-contract",
        action="store_true",
        help="Validate the Phase 12 schemas and confirm the blank manifest is rejected",
    )
    args = parser.parse_args()
    try:
        if args.check_contract:
            if args.bundle_dir is not None or args.source_archive is not None:
                parser.error("--check-contract cannot be combined with bundle paths.")
            _check_contract_files()
            return 0
        if args.bundle_dir is None or args.source_archive is None:
            parser.error(
                "bundle_dir and --source-archive are required unless using --check-contract."
            )
        validate_bundle(args.bundle_dir, args.source_archive)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
        print(f"Bundle validation failed: {exc}", file=sys.stderr)
        return 2
    print(
        "Bundle structure, listed file digests, and export source tags passed. "
        "This does not prove physical truth, protocol approval, label independence, "
        "or valid conclusions."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

