"""PostgreSQL-only acceptance coverage for per-washroom alert serialization."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from app.db.base import Base
from app.models import (
    AlertEvent,
    Device,
    Facility,
    Incident,
    Organization,
    Sensor,
    SensorReading,
    TelemetryEvent,
    Washroom,
    WashroomAlertState,
)
from app.services.alert_state_machine import process_alert_state


def test_postgres_serializes_concurrent_alert_openings() -> None:
    if os.getenv("IOTSENSE_TEST_POSTGRES_CONCURRENCY") != "1":
        pytest.skip("enabled only for the disposable PostgreSQL CI service")

    database_url = make_url(os.environ["DATABASE_URL"])
    if (
        database_url.drivername != "postgresql+psycopg"
        or database_url.host not in {"localhost", "127.0.0.1"}
        or database_url.database != "iotsense"
        or database_url.username != "iotsense_test"
    ):
        pytest.skip("refusing to run outside the named disposable PostgreSQL CI database")

    base_engine = create_engine(database_url, pool_size=4, max_overflow=0)
    schema = f"test_phase6_{uuid4().hex}"
    schema_engine = base_engine.execution_options(schema_translate_map={None: schema})
    with base_engine.begin() as connection:
        connection.execute(CreateSchema(schema))

    try:
        Base.metadata.create_all(schema_engine)
        org_id, facility_id, room_id, device_id, sensor_id = (uuid4() for _ in range(5))
        observed = datetime(2026, 12, 1, 10, 2, tzinfo=UTC)
        now = observed + timedelta(seconds=10)
        event_id, reading_id = uuid4(), uuid4()

        with Session(schema_engine) as db:
            db.add(Organization(id=org_id, name="Concurrency test", status="active"))
            db.flush()
            db.add(
                Facility(
                    id=facility_id,
                    organization_id=org_id,
                    name="Concurrency facility",
                    status="active",
                )
            )
            db.flush()
            db.add(
                Washroom(
                    id=room_id,
                    facility_id=facility_id,
                    name="Concurrency room",
                    status="active",
                    capability_state="unverified",
                )
            )
            db.flush()
            db.add_all(
                [
                    Device(
                        id=device_id,
                        washroom_id=room_id,
                        name="Concurrency device",
                        device_key_hash=uuid4().hex,
                        status="online",
                    ),
                    Sensor(
                        id=sensor_id,
                        device_id=device_id,
                        sensor_key="mq135",
                        model="test",
                        sensor_type="MQ-135",
                        status="unverified",
                        interface_metadata={},
                        calibration_metadata={
                            "calibration_version": "ci-site-v1",
                            "baseline_index": 10,
                            "attention_index": 50,
                            "alert_index": 40,
                            "alert_severity": "high",
                            "approval": {
                                "status": "approved",
                                "approved_by": "ci-reviewer",
                                "approved_at": "2026-11-30T12:00:00Z",
                            },
                        },
                    ),
                ]
            )
            db.flush()
            db.add(
                TelemetryEvent(
                    id=event_id,
                    device_id=device_id,
                    sequence=0,
                    observed_at=observed,
                    firmware_version="ci",
                    source_mode="live_hardware",
                    payload_hash=uuid4().hex,
                    validation_result="accepted",
                )
            )
            db.flush()
            db.add_all(
                [
                    SensorReading(
                        id=reading_id,
                        telemetry_event_id=event_id,
                        sensor_id=sensor_id,
                        sensor_key="mq135",
                        metric="relative_index",
                        raw_value=Decimal("50"),
                        unit="1",
                        quality="valid",
                        observed_at=observed,
                        metadata_json={},
                    ),
                    WashroomAlertState(
                        id=uuid4(),
                        washroom_id=room_id,
                        state="deterioration_pending",
                        deterioration_since=observed - timedelta(seconds=120),
                        last_valid_at=observed,
                        last_transition_at=observed,
                        calibration_version="ci-site-v1",
                    ),
                ]
            )
            db.commit()

        barrier = Barrier(2)

        def evaluate() -> tuple[bool, object]:
            with Session(schema_engine) as db:
                barrier.wait(timeout=10)
                transition = process_alert_state(db, washroom_id=room_id, now=now)
                db.commit()
                assert transition.incident is not None
                return transition.opened, transition.incident.id

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _index: evaluate(), range(2)))

        assert sorted(opened for opened, _incident_id in results) == [False, True]
        assert len({incident_id for _opened, incident_id in results}) == 1
        with Session(schema_engine) as db:
            assert db.scalar(select(func.count()).select_from(Incident)) == 1
            assert db.scalar(
                select(func.count()).select_from(AlertEvent).where(AlertEvent.event_type == "created")
            ) == 1
            state = db.scalar(select(WashroomAlertState).where(WashroomAlertState.washroom_id == room_id))
            assert state is not None and state.state == "active"
    finally:
        with base_engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        base_engine.dispose()

