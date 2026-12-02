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
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "docs/phase-12/templates/evaluation-manifest.schema.json"
HASH_PATTERN = re.compile(r"^[0-9a-fA-F]{64}$")
EXPECTED_ARTIFACTS = {
    "predictions_sha256": "predictions.csv",
    "metrics_sha256": "metrics.json",
    "report_sha256": "report.md",
}
PHYSICAL_RECORDS = {"sensor_reading", "hygiene_score"}
HUMAN_RECORDS = {"research_inspection", "cleaning_confirmation"}


class BundleError(ValueError):
    """Raised when a bundle fails a structural or digest check."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _bundle_file(root: Path, relative: str) -> Path:
    if not isinstance(relative, str) or not relative or "\\" in relative:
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
    resolved = target.resolve(strict=True)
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
            'Install the backend development dependencies first: '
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


def _verify_checksum_file(root: Path) -> set[str]:
    checksum_path = _bundle_file(root, "checksums.sha256")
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
    if set(expected) != actual_files:
        missing = sorted(actual_files - set(expected))
        extra = sorted(set(expected) - actual_files)
        raise BundleError(f"Checksum inventory mismatch; missing={missing}, extra={extra}")
    for relative, digest in expected.items():
        if _sha256(_bundle_file(root, relative)) != digest:
            raise BundleError(f"Checksum mismatch: {relative}")
    return actual_files


def _verify_research_export(archive_path: Path, expected_digest: str) -> None:
    if not archive_path.is_file():
        raise BundleError("The source research export archive does not exist.")
    if _sha256(archive_path) != expected_digest.lower():
        raise BundleError("Source research export SHA-256 does not match the manifest.")
    try:
        with zipfile.ZipFile(archive_path) as archive:
            if set(archive.namelist()) != {"data.csv", "manifest.json"}:
                raise BundleError("Source export must contain exactly data.csv and manifest.json.")
            csv_bytes = archive.read("data.csv")
            export_manifest = json.loads(archive.read("manifest.json"))
    except (OSError, zipfile.BadZipFile, KeyError, json.JSONDecodeError) as exc:
        raise BundleError(f"Could not read the source research export: {exc}") from exc
    if hashlib.sha256(csv_bytes).hexdigest() != export_manifest.get("csv_sha256"):
        raise BundleError("The source export's CSV digest does not match its manifest.")
    if export_manifest.get("source_modes") != ["live_hardware"]:
        raise BundleError("Source export is not restricted to live_hardware records.")

    try:
        text = csv_bytes.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text, newline=""))
        rows = list(reader)
    except (UnicodeDecodeError, csv.Error) as exc:
        raise BundleError(f"Source export CSV is invalid: {exc}") from exc
    if not rows or len(rows) != export_manifest.get("record_count"):
        raise BundleError("Source export is empty or its row count disagrees with its manifest.")
    types_seen: set[str] = set()
    labels_seen: set[str] = set()
    counts_by_type: dict[str, int] = {}
    seen_records: set[tuple[str, str]] = set()
    for number, row in enumerate(rows, 2):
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
        record_identity = (record_type, row["record_id"])
        if record_identity in seen_records:
            raise BundleError(f"Row {number} duplicates a record identity.")
        seen_records.add(record_identity)
        types_seen.add(record_type)
        counts_by_type[record_type] = counts_by_type.get(record_type, 0) + 1
        if record_type == "research_inspection":
            labels_seen.add(row.get("inspection_label", ""))

    if "sensor_reading" not in types_seen or "research_inspection" not in types_seen:
        raise BundleError(
            "Source export must include raw physical sensor readings and "
            "independent research labels."
        )
    if not labels_seen or not labels_seen <= {"clean", "moderate", "dirty"}:
        raise BundleError("Research inspections are missing or contain unsupported labels.")
    if counts_by_type != export_manifest.get("record_counts_by_type"):
        raise BundleError("Source export record counts by type disagree with its manifest.")


def validate_bundle(bundle_dir: Path, source_archive: Path) -> None:
    root = bundle_dir.resolve(strict=True)
    if not root.is_dir():
        raise BundleError("Bundle path must be a directory.")
    manifest_path = _bundle_file(root, "manifest.json")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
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
    for key, relative in file_paths.items():
        path = _bundle_file(root, relative)
        if _sha256(path) != referenced[key].lower():
            raise BundleError(f"Manifest digest mismatch for {relative}.")

    _verify_checksum_file(root)
    _verify_research_export(source_archive, manifest["source_dataset"]["sha256"])

    denominators = manifest["denominators"]
    if denominators["eligible"] > denominators["collected"]:
        raise BundleError("Eligible denominator cannot exceed collected records.")
    if denominators["matched_labels"] > denominators["eligible"]:
        raise BundleError("Matched-label denominator cannot exceed eligible records.")
    if any(
        count > denominators["matched_labels"]
        for count in denominators["scored_by_model"].values()
    ):
        raise BundleError("A model's scored denominator cannot exceed matched labels.")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check Phase 12 evaluation bundle schema, hashes, and source tags."
    )
    parser.add_argument(
        "bundle_dir", type=Path, help="Completed immutable evaluation bundle directory"
    )
    parser.add_argument(
        "--source-archive",
        required=True,
        type=Path,
        help="Access-controlled research ZIP export",
    )
    args = parser.parse_args()
    try:
        validate_bundle(args.bundle_dir, args.source_archive)
    except (BundleError, OSError) as exc:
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
