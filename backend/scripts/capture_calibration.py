"""Capture a labeled reference session from persisted physical MQ-135 telemetry."""
from __future__ import annotations

import argparse
import csv
from datetime import UTC, datetime
from pathlib import Path
import time
from uuid import UUID, uuid4

from sqlalchemy import select

from app.models import Device, Sensor, SensorReading, TelemetryEvent, Washroom
from scripts.characterize_calibration import REQUIRED_COLUMNS


def capture_rows(session, device_id, start, end):
    from app.models import Facility

    return session.execute(
        select(SensorReading, Sensor.id, Facility.id)
        .join(Sensor, Sensor.id == SensorReading.sensor_id)
        .join(TelemetryEvent, TelemetryEvent.id == SensorReading.telemetry_event_id)
        .join(Device, Device.id == Sensor.device_id)
        .join(Washroom, Washroom.id == Device.washroom_id)
        .join(Facility, Facility.id == Washroom.facility_id)
        .where(
            Device.id == device_id,
            TelemetryEvent.device_id == device_id,
            TelemetryEvent.source_mode == "live_hardware",
            TelemetryEvent.validation_result == "accepted",
            Sensor.sensor_key == "mq135",
            SensorReading.sensor_key == "mq135",
            SensorReading.metric == "relative_index",
            SensorReading.unit == "1",
            SensorReading.quality.in_(["valid", "uncalibrated"]),
            SensorReading.raw_value.between(0, 100),
            SensorReading.observed_at >= start,
            SensorReading.observed_at <= end,
            SensorReading.received_at <= end,
        )
        .order_by(SensorReading.observed_at, SensorReading.id)
    ).all()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device-id", required=True, type=UUID)
    parser.add_argument("--condition", required=True, choices=["control_low", "control_high"])
    parser.add_argument("--labeler", required=True, help="Independent reference observer")
    parser.add_argument("--protocol", required=True)
    parser.add_argument("--dataset-version", required=True)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not 30 <= args.seconds <= 600:
        parser.error("Capture duration must be between 30 and 600 seconds")
    if any(not value.strip() for value in (args.labeler, args.protocol, args.dataset_version)):
        parser.error("Labeler, protocol and dataset version must be nonempty")
    if args.output.exists():
        parser.error("Use a new output file for each reference session")
    from app.db.session import SessionLocal

    with SessionLocal() as session:
        if not session.scalar(select(Sensor.id).where(Sensor.device_id == args.device_id, Sensor.sensor_key == "mq135")):
            parser.error("Device has no registered MQ-135 sensor")
    start = datetime.now(UTC)
    print(f"Collecting {args.condition} readings for {args.seconds} seconds...", flush=True)
    time.sleep(args.seconds)
    end = datetime.now(UTC)
    session_id = str(uuid4())
    with SessionLocal() as session:
        rows = capture_rows(session, args.device_id, start, end)
        if len(rows) < 3:
            raise SystemExit("Insufficient physical readings; verify the gateway and repeat this session.")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=sorted(REQUIRED_COLUMNS))
            writer.writeheader()
            for reading, sensor_id, site_id in rows:
                writer.writerow({
                    "observation_id": reading.id, "observed_at": reading.observed_at.isoformat(),
                    "site_id": site_id, "sensor_id": sensor_id, "sensor_key": reading.sensor_key,
                    "metric": reading.metric, "value": reading.raw_value, "unit": reading.unit,
                    "quality": reading.quality, "source_mode": "live_hardware",
                    "split": "development", "session_id": session_id,
                    "independent_label": args.condition, "reference_labeler_id": args.labeler,
                    "dataset_version": args.dataset_version, "protocol_id": args.protocol,
                })
    print(f"Captured {len(rows)} observations to {args.output}. Calibration remains pending review.")


if __name__ == "__main__":
    main()
