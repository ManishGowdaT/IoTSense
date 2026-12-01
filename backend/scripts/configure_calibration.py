"""Validate a reviewed MQ-135 calibration and explicitly apply it to one sensor."""

from __future__ import annotations

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select

from app.services.rules_v1 import Observation, RuleConfig, ScoreBands, evaluate


def validate_calibration(value: object) -> dict:
    if not isinstance(value, dict):
        raise ValueError("Calibration must be a JSON object")
    now = datetime.now(UTC)
    result = evaluate(
        washroom_id=uuid4(),
        now=now,
        observations=[
            Observation(
                id=uuid4(),
                sensor_key="mq135",
                metric="relative_index",
                value=0,
                unit="1",
                quality="valid",
                observed_at=now,
                calibration_metadata=value,
            )
        ],
        config=RuleConfig(score_bands=ScoreBands(80, 50, "validation-only", "validator")),
    )
    # Validation bands above are local checks and are never persisted or applied.
    if result.score is None:
        raise ValueError(
            "Calibration requires reviewed anchors, version and timezone-aware approval"
        )
    if "alert_index" in value:
        threshold = value["alert_index"]
        if (
            isinstance(threshold, bool)
            or not isinstance(threshold, (int, float))
            or not value["baseline_index"] < threshold <= 100
            or value.get("alert_severity") not in {"low", "medium", "high"}
        ):
            raise ValueError(
                "Alert configuration requires an index above baseline and explicit severity"
            )
    characterization = value.get("characterization")
    if characterization is not None:
        if not isinstance(characterization, dict):
            raise ValueError("Characterization provenance must be a JSON object")
        required = {"site_id", "sensor_id", "dataset_version", "protocol_id", "dataset_sha256"}
        if not required.issubset(characterization):
            raise ValueError(
                "Characterized calibration is missing site, sensor, dataset, or protocol provenance"
            )
        if characterization.get("method") != "median_of_independent_session_medians-v1":
            raise ValueError("Unsupported characterization fit method")
        if (
            characterization.get("split") != "development"
            or characterization.get("response_direction") != "increasing"
        ):
            raise ValueError("Only increasing-response development characterization can be applied")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", str(characterization["dataset_sha256"])):
            raise ValueError("Characterization dataset_sha256 must be a 64-character digest")
        try:
            UUID(str(characterization["site_id"]))
            UUID(str(characterization["sensor_id"]))
        except ValueError as exc:
            raise ValueError("Characterization site_id and sensor_id must be UUIDs") from exc
    return value


def validate_characterization_scope(value: dict, *, sensor_id: UUID, site_id: UUID) -> None:
    """Prevent a site-derived calibration from being applied to another sensor/site."""
    characterization = value.get("characterization")
    if characterization is None:
        return  # Preserve explicitly reviewed legacy calibration files.
    if characterization.get("sensor_id") != str(sensor_id) or characterization.get(
        "site_id"
    ) != str(site_id):
        raise ValueError("Characterization candidate is bound to a different sensor or facility")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--sensor-id", type=UUID)
    parser.add_argument(
        "--apply", action="store_true", help="Explicitly persist to the configured database"
    )
    arguments = parser.parse_args()
    calibration = validate_calibration(json.loads(arguments.file.read_text(encoding="utf-8-sig")))
    if not arguments.apply:
        print(
            "Calibration validated. Database unchanged. Supply --sensor-id and --apply to persist."
        )
        return
    if arguments.sensor_id is None:
        parser.error("--apply requires --sensor-id")
    from app.db.session import SessionLocal
    from app.models import AuditLog, Device, Facility, Sensor, Washroom

    with SessionLocal() as session:
        sensor = session.scalar(
            select(Sensor).where(Sensor.id == arguments.sensor_id).with_for_update()
        )
        if sensor is None or sensor.sensor_key != "mq135":
            raise ValueError("Select an existing MQ-135 sensor")
        if sensor.calibration_metadata == calibration:
            print("Calibration already applied")
            return
        organization_id = session.scalar(
            select(Facility.organization_id)
            .join(Washroom, Washroom.facility_id == Facility.id)
            .join(Device, Device.washroom_id == Washroom.id)
            .where(Device.id == sensor.device_id)
        )
        site_id = session.scalar(
            select(Facility.id)
            .join(Washroom, Washroom.facility_id == Facility.id)
            .join(Device, Device.washroom_id == Washroom.id)
            .where(Device.id == sensor.device_id)
        )
        if site_id is None:
            raise ValueError("The selected sensor is not assigned to a facility")
        validate_characterization_scope(calibration, sensor_id=sensor.id, site_id=site_id)
        previous = dict(sensor.calibration_metadata or {})
        sensor.calibration_metadata = calibration
        session.add(
            AuditLog(
                id=uuid4(),
                organization_id=organization_id,
                action="sensor.calibration.configure",
                resource_type="sensor",
                resource_id=str(sensor.id),
                outcome="success",
                metadata_json={
                    "previous": previous,
                    "calibration": calibration,
                    "operator": calibration["approval"]["approved_by"],
                },
            )
        )
        session.commit()
    print(
        "Calibration applied. Future events use this version. Existing score evidence is preserved."
    )


if __name__ == "__main__":
    main()
