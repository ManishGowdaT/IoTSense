"""Validate a reviewed MQ-135 calibration and explicitly apply it to one sensor."""
from __future__ import annotations

import argparse
import json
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
        washroom_id=uuid4(), now=now,
        observations=[Observation(
            id=uuid4(), sensor_key="mq135", metric="relative_index", value=0,
            unit="1", quality="valid", observed_at=now,
            calibration_metadata=value,
        )],
        config=RuleConfig(score_bands=ScoreBands(80, 50, "validation-only", "validator")),
    )
    # Validation bands above are local checks and are never persisted or applied.
    if result.score is None:
        raise ValueError("Calibration requires reviewed anchors, version and timezone-aware approval")
    if "alert_index" in value:
        threshold = value["alert_index"]
        if (isinstance(threshold, bool) or not isinstance(threshold, (int, float))
                or not value["baseline_index"] < threshold <= 100
                or value.get("alert_severity") not in {"low", "medium", "high"}):
            raise ValueError("Alert configuration requires an index above baseline and explicit severity")
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--sensor-id", type=UUID)
    parser.add_argument("--apply", action="store_true", help="Explicitly persist to the configured database")
    arguments = parser.parse_args()
    calibration = validate_calibration(json.loads(arguments.file.read_text(encoding="utf-8-sig")))
    if not arguments.apply:
        print("Calibration validated. Database unchanged. Supply --sensor-id and --apply to persist.")
        return
    if arguments.sensor_id is None:
        parser.error("--apply requires --sensor-id")
    from app.db.session import SessionLocal
    from app.models import AuditLog, Device, Facility, Sensor, Washroom
    with SessionLocal() as session:
        sensor = session.scalar(select(Sensor).where(Sensor.id == arguments.sensor_id).with_for_update())
        if sensor is None or sensor.sensor_key != "mq135":
            raise ValueError("Select an existing MQ-135 sensor")
        if sensor.calibration_metadata == calibration:
            print("Calibration already applied")
            return
        organization_id = session.scalar(select(Facility.organization_id).join(
            Washroom, Washroom.facility_id == Facility.id).join(
            Device, Device.washroom_id == Washroom.id).where(Device.id == sensor.device_id))
        previous = dict(sensor.calibration_metadata or {})
        sensor.calibration_metadata = calibration
        session.add(AuditLog(
            id=uuid4(), organization_id=organization_id, action="sensor.calibration.configure",
            resource_type="sensor", resource_id=str(sensor.id), outcome="success",
            metadata_json={"previous": previous, "calibration": calibration,
                           "operator": calibration["approval"]["approved_by"]},
        ))
        session.commit()
    print("Calibration applied. Future events use this version. Existing score evidence is preserved.")


if __name__ == "__main__":
    main()
