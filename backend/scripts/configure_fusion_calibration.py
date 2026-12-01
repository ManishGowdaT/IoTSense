"""Validate and explicitly apply an approved four-channel site calibration."""

from __future__ import annotations

import argparse
import json
import math
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from app.services.fusion_v1 import CHANNEL_BY_KEY

UNIT_BY_CHANNEL = {key: spec.unit for key, spec in CHANNEL_BY_KEY.items()}
LIMITS = {
    "mq135.relative_index": (0.0, 100.0),
    "bme680.gas_resistance_ohm": (0.000001, 1_000_000_000.0),
    "bme680.relative_humidity_pct": (0.0, 100.0),
    "bme680.temperature_c": (-40.0, 85.0),
}


def validate_fusion_calibration(value: object) -> dict:
    if not isinstance(value, dict):
        raise ValueError("Fusion calibration must be a JSON object")
    try:
        site_id = UUID(str(value["site_id"]))
    except (KeyError, ValueError) as exc:
        raise ValueError("site_id must be a registered facility UUID") from exc
    version = value.get("version")
    if not isinstance(version, str) or not version.strip() or len(version) > 48:
        raise ValueError("version must contain 1–48 characters")
    approval = value.get("approval")
    if not isinstance(approval, dict) or approval.get("status") != "approved":
        raise ValueError("An explicitly approved calibration record is required")
    approved_by = approval.get("approved_by")
    approved_at = approval.get("approved_at")
    if not isinstance(approved_by, str) or not approved_by.strip():
        raise ValueError("approval.approved_by is required")
    if not isinstance(approved_at, str):
        raise ValueError("approval.approved_at must be a timezone-aware ISO timestamp")
    try:
        parsed_approval = datetime.fromisoformat(approved_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("approval.approved_at must be a timezone-aware ISO timestamp") from exc
    if parsed_approval.tzinfo is None or parsed_approval.utcoffset() is None:
        raise ValueError("approval.approved_at must include a timezone")
    if parsed_approval.astimezone(UTC) > datetime.now(UTC):
        raise ValueError("approval.approved_at cannot be in the future")
    channels = value.get("channels")
    if not isinstance(channels, list):
        raise ValueError("channels must be a list containing the four weighted channels")
    normalized: dict[str, dict[str, object]] = {}
    for row in channels:
        if not isinstance(row, dict):
            raise ValueError("Each channel calibration must be an object")
        try:
            sensor_id = UUID(str(row["sensor_id"]))
            key = f"{row['sensor_key']}.{row['metric']}"
            unit = row["unit"]
            clean = float(row["clean_reference"])
            concern = float(row["concern_reference"])
            dataset_hash = str(row["dataset_sha256"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                "Channel record is missing identity, anchors, unit or dataset hash"
            ) from exc
        if isinstance(row["clean_reference"], bool) or isinstance(row["concern_reference"], bool):
            raise ValueError("Boolean values cannot be used as calibration anchors")
        if key not in CHANNEL_BY_KEY or key in normalized:
            raise ValueError("Each required channel must appear exactly once")
        if unit != UNIT_BY_CHANNEL[key]:
            raise ValueError(f"{key} requires unit {UNIT_BY_CHANNEL[key]}")
        low, high = LIMITS[key]
        if (
            not math.isfinite(clean)
            or not math.isfinite(concern)
            or clean == concern
            or not low <= clean <= high
            or not low <= concern <= high
        ):
            raise ValueError(f"{key} anchors must be distinct finite values in the supported range")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", dataset_hash):
            raise ValueError(f"{key} requires a source dataset SHA-256 digest")
        normalized[key] = {
            "sensor_id": sensor_id,
            "sensor_key": row["sensor_key"],
            "metric": row["metric"],
            "unit": unit,
            "clean_reference": clean,
            "concern_reference": concern,
            "dataset_sha256": dataset_hash.lower(),
        }
    if normalized.keys() != CHANNEL_BY_KEY.keys():
        raise ValueError("All four weighted channels are required")
    return {
        "site_id": site_id,
        "version": version.strip(),
        "approval": {
            "status": "approved",
            "approved_by": approved_by.strip(),
            "approved_at": parsed_approval.isoformat(),
        },
        "channels": normalized,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--apply", action="store_true", help="Persist to the configured database")
    arguments = parser.parse_args()
    candidate = validate_fusion_calibration(
        json.loads(arguments.file.read_text(encoding="utf-8-sig"))
    )
    if not arguments.apply:
        print("Calibration validated; database unchanged. Supply --apply to persist.")
        return

    from sqlalchemy import select

    from app.db.session import SessionLocal
    from app.models import AuditLog, Device, Facility, Sensor, Washroom

    site_id: UUID = candidate["site_id"]
    channel_rows: dict[str, dict[str, object]] = candidate["channels"]
    sensor_ids = {row["sensor_id"] for row in channel_rows.values()}
    with SessionLocal() as session:
        registered = session.execute(
            select(Sensor, Facility.id, Facility.organization_id)
            .join(Device, Device.id == Sensor.device_id)
            .join(Washroom, Washroom.id == Device.washroom_id)
            .join(Facility, Facility.id == Washroom.facility_id)
            .where(Sensor.id.in_(sensor_ids))
            .with_for_update()
        ).all()
        by_id = {
            sensor.id: (sensor, facility_id, organization_id)
            for sensor, facility_id, organization_id in registered
        }
        if set(by_id) != sensor_ids:
            raise ValueError("One or more sensor IDs are not registered")
        if any(facility_id != site_id for _, facility_id, _ in by_id.values()):
            raise ValueError("Every calibrated sensor must belong to the specified facility")
        for row in channel_rows.values():
            sensor, _, _ = by_id[row["sensor_id"]]
            if sensor.sensor_key != row["sensor_key"]:
                raise ValueError("Channel sensor identity does not match the registered sensor")
        grouped: dict[UUID, dict[str, dict[str, object]]] = {}
        for row in channel_rows.values():
            grouped.setdefault(row["sensor_id"], {})[row["metric"]] = {
                "clean_reference": row["clean_reference"],
                "concern_reference": row["concern_reference"],
                "dataset_sha256": row["dataset_sha256"],
            }
        approval = candidate["approval"]
        changed = 0
        for sensor_id, channel_config in grouped.items():
            sensor, _, organization_id = by_id[sensor_id]
            metadata = dict(sensor.calibration_metadata or {})
            updated_fusion = {
                "site_id": str(site_id),
                "version": candidate["version"],
                "approval": approval,
                "channels": channel_config,
            }
            if metadata.get("phase5_fusion") == updated_fusion:
                continue
            previous = dict(metadata)
            metadata["phase5_fusion"] = updated_fusion
            sensor.calibration_metadata = metadata
            session.add(
                AuditLog(
                    id=uuid4(),
                    organization_id=organization_id,
                    action="sensor.fusion_calibration.configure",
                    resource_type="sensor",
                    resource_id=str(sensor_id),
                    outcome="success",
                    metadata_json={"previous": previous, "phase5_fusion": updated_fusion},
                )
            )
            changed += 1
        session.commit()
    print(f"Approved Phase 5 calibration applied to {changed} sensor(s).")


if __name__ == "__main__":
    main()
