"""Rehearse gateway/API integration against a dedicated local PostgreSQL cluster.

Run using backend/.venv/Scripts/python.exe tools/phase2_integration.py.
Credentials are generated once under ignored secrets/phase2-integration.json.
The cluster listens only on loopback port 55432. Services started here are stopped
on exit. Existing database services and backend .env files are untouched.
"""
from __future__ import annotations

import json
import hashlib
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
from datetime import UTC, datetime
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))
PG_BIN = Path("C:/Program Files/PostgreSQL/18/bin")
STATE = ROOT / "secrets/phase2-integration.json"
DATA = ROOT / "output/phase2-postgres"
REPORT = ROOT / "docs/operations/Phase-2-Integration-Results.json"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def postgres(command: str, *arguments: str, env=None) -> None:
    # A real log file avoids Windows daemon descendants keeping a PIPE open.
    with (ROOT / "output/phase2-command.log").open("a") as output:
        subprocess.run(
            [str(PG_BIN / f"{command}.exe"), *arguments], check=True,
            env=env, stdout=output, stderr=output, stdin=subprocess.DEVNULL,
            creationflags=HIDDEN, timeout=60,
        )


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-backup", action="store_true")
    arguments = parser.parse_args()
    import httpx
    import psycopg
    from pwdlib import PasswordHash
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from gateway.outbox import TelemetryOutbox
    from gateway.telemetry import map_firmware_record

    STATE.parent.mkdir(exist_ok=True)
    if STATE.exists():
        configuration = json.loads(STATE.read_text())
    else:
        configuration = {
            "database_password": secrets.token_urlsafe(32),
            "login_email": "phase2-admin@example.com",
            "login_password": secrets.token_urlsafe(24),
        }
        with STATE.open("x") as stream:
            json.dump(configuration, stream)

    db_password = configuration["database_password"]
    db_url = f"postgresql+psycopg://phase2_operator:{db_password}@127.0.0.1:55432/iotsense_phase2"
    environment = {
        **os.environ, "DATABASE_URL": db_url, "APP_ENV": "test",
        "SECURE_COOKIES": "false", "CORS_ORIGINS": "[]",
        "PGPASSWORD": db_password,
    }
    DATA.parent.mkdir(exist_ok=True)
    if not DATA.exists():
        password_file = STATE.parent / "phase2-init-password.txt"
        try:
            password_file.write_text(db_password)
            postgres("initdb", "-D", str(DATA), "-U", "phase2_operator",
                     "--auth=scram-sha-256", "--encoding=UTF8", "--locale=C",
                     f"--pwfile={password_file}")
        finally:
            password_file.unlink(missing_ok=True)

    started_database = False
    api = None
    log = None
    try:
        # Refuse a competing listener. pg_ctl cannot bind and this run stops.
        try:
            postgres("pg_ctl", "-D", str(DATA), "status")
        except subprocess.CalledProcessError:
            postgres("pg_ctl", "-D", str(DATA), "-l", str(DATA.parent / "phase2-postgres.log"),
                     "-o", "-h 127.0.0.1 -p 55432", "-w", "start")
        started_database = True
        with psycopg.connect(host="127.0.0.1", port=55432, user="phase2_operator",
                              password=db_password, dbname="postgres", autocommit=True) as connection:
            if not connection.execute("SELECT 1 FROM pg_database WHERE datname = 'iotsense_phase2'").fetchone():
                connection.execute('CREATE DATABASE iotsense_phase2')
        migration = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=ROOT / "backend", env=environment, capture_output=True, creationflags=HIDDEN,
        )
        if migration.returncode:
            raise RuntimeError("Isolated Alembic migration failed; inspect schema before retrying")

        from app.models import Facility, Organization, User, Washroom
        engine = create_engine(db_url)
        with Session(engine) as session:
            organization = session.scalar(select(Organization).where(Organization.name == "Phase 2 isolated campus"))
            if organization is None:
                organization = Organization(id=uuid4(), name="Phase 2 isolated campus", status="active")
                session.add(organization)
                session.flush()
                facility = Facility(id=uuid4(), organization_id=organization.id,
                                    name="Main building", timezone="Asia/Kolkata", status="active")
                session.add(facility)
                session.flush()
                room = Washroom(id=uuid4(), facility_id=facility.id,
                                name="North Wing · Washroom 1", status="active", capability_state="unverified")
                user = User(id=uuid4(), organization_id=organization.id,
                            email_normalized=configuration["login_email"], display_name="Phase 2 Admin",
                            role="facility_admin", status="active",
                            password_hash=PasswordHash.recommended().hash(configuration["login_password"]))
                session.add_all([room, user])
                session.commit()
            room_id = str(session.scalar(select(Washroom.id).join(Facility).where(
                Facility.organization_id == organization.id, Washroom.name == "North Wing · Washroom 1")))

        log = (DATA.parent / "phase2-api.log").open("a")
        api = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "58000"],
            cwd=ROOT / "backend", env=environment, stdout=log, stderr=log, creationflags=HIDDEN,
        )
        with httpx.Client(base_url="http://127.0.0.1:58000", timeout=5) as client:
            for _ in range(40):
                if api.poll() is not None:
                    raise RuntimeError("Isolated API failed to start; inspect output/phase2-api.log")
                try:
                    if client.get("/api/v1/ready").status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.25)
            else:
                raise RuntimeError("Isolated API readiness timed out")

            response = client.post("/api/v1/auth/login", json={
                "email": configuration["login_email"], "password": configuration["login_password"]})
            response.raise_for_status()
            csrf = {"X-CSRF-Token": client.cookies.get("iotsense_csrf", "")}
            # Device provisioning is performed through the authorized API.
            provisioned = client.post("/api/v1/devices", headers=csrf, json={
                "name": "Phase 2 capture replay", "washroom_id": room_id,
                "expected_sensor_keys": ["mq135", "mq3", "bme680"]})
            provisioned.raise_for_status()
            device = provisioned.json()
            device_key = device["device_key"]
            configuration["device_key"] = device_key
            configuration["device_id"] = device["device"]["id"]
            STATE.write_text(json.dumps(configuration))

            capture = ROOT / "output/phase-1-com13-environment-run.log"
            frames = [json.loads(line) for line in capture.read_text(encoding="utf-8-sig").splitlines()
                      if line.startswith('{"type":"telemetry"')]
            for number, frame in enumerate(frames):
                payload = map_firmware_record(frame, gateway_sequence=number,
                                               firmware_version="recorded-phase1-replay")
                for observation in payload["observations"]:
                    observation["metadata"]["integration_replay"] = True
                    observation["metadata"]["original_wall_clock_unknown"] = True
                accepted = client.post("/api/v1/telemetry", headers={"X-Device-Key": device_key}, json=payload)
                accepted.raise_for_status()
                duplicate = client.post("/api/v1/telemetry", headers={"X-Device-Key": device_key}, json=payload)
                duplicate.raise_for_status()
            live = client.get("/api/v1/washrooms/live")
            live.raise_for_status()
            headers = {"X-Device-Key": device_key}
            high_water = client.get("/api/v1/telemetry/sequence", headers=headers)
            high_water.raise_for_status()
            assert high_water.json()["latest_sequence"] == len(frames) - 1
            spool_path = ROOT / f"output/phase2-outbox-{uuid4().hex}.sqlite3"
            outbox = TelemetryOutbox(spool_path)
            outbox.initialize_sequence(len(frames))
            for frame in frames:
                outbox.enqueue(frame, firmware_version="recorded-phase1-outbox-replay")
            # Reopen the spool to represent an offline gateway restart.
            outbox = TelemetryOutbox(spool_path)
            pending = outbox.pending()
            assert len(pending) == len(frames)
            for item in pending:
                payload = item["payload"]
                for observation in payload["observations"]:
                    observation["metadata"]["integration_replay"] = True
                    observation["metadata"]["original_wall_clock_unknown"] = True
                outbox.mark_attempt(item["sequence"])
                accepted = client.post("/api/v1/telemetry", headers=headers, json=payload)
                accepted.raise_for_status()
                retry = client.post("/api/v1/telemetry", headers=headers, json=payload)
                retry.raise_for_status()
                assert retry.json()["duplicate"] is True
                outbox.acknowledge(item["sequence"])
            assert not TelemetryOutbox(spool_path).pending()
            # Source receipts remain durable after acknowledgement.
            for frame in frames:
                _, inserted = outbox.enqueue(frame, firmware_version="recorded-phase1-outbox-replay")
                assert inserted is False
            with Session(engine) as session:
                from sqlalchemy import func
                from app.models import SensorReading, TelemetryEvent
                from uuid import UUID
                event_ids = select(TelemetryEvent.id).where(TelemetryEvent.device_id == UUID(configuration["device_id"]))
                count = session.scalar(select(func.count()).select_from(TelemetryEvent).where(
                    TelemetryEvent.device_id == UUID(configuration["device_id"])))
                assert count == len(frames) * 2
                rows = session.scalars(select(SensorReading).where(
                    SensorReading.telemetry_event_id.in_(event_ids), SensorReading.metric == "analog_raw"))
                actual = sorted((row.sensor_key, int(row.raw_value)) for row in rows)
                expected = sorted((key, frame[f"{key}_raw"]) for frame in frames for key in ("mq135", "mq3")) * 2
                assert actual == sorted(expected)
            revoked = client.post(f"/api/v1/devices/{configuration['device_id']}/revoke", headers=csrf)
            revoked.raise_for_status()
            assert client.get("/api/v1/telemetry/sequence", headers=headers).status_code == 401
            backup_result = None
            if arguments.verify_backup:
                restore_database = "iotsense_restore_" + uuid4().hex[:12]
                archive = STATE.parent / f"{restore_database}.dump"
                connection_arguments = ["-h", "127.0.0.1", "-p", "55432", "-U", "phase2_operator"]
                postgres("pg_dump", *connection_arguments, "-d", "iotsense_phase2",
                         "--format=custom", "--no-owner", "--file", str(archive), env=environment)
                postgres("pg_restore", "--list", str(archive), env=environment)
                postgres("createdb", *connection_arguments, restore_database, env=environment)
                postgres("pg_restore", *connection_arguments, "-d", restore_database,
                         "--no-owner", "--exit-on-error", str(archive), env=environment)
                tables = ("telemetry_events", "sensor_readings", "hygiene_scores", "score_inputs")
                with psycopg.connect(host="127.0.0.1", port=55432, user="phase2_operator",
                                      password=db_password, dbname=restore_database) as restored:
                    with psycopg.connect(host="127.0.0.1", port=55432, user="phase2_operator",
                                          password=db_password, dbname="iotsense_phase2") as source:
                        from psycopg import sql
                        for table in tables:
                            query = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))
                            assert source.execute(query).fetchone() == restored.execute(query).fetchone()
                        assert source.execute("SELECT version_num FROM alembic_version").fetchall() == restored.execute("SELECT version_num FROM alembic_version").fetchall()
                backup_result = {"restored_database": restore_database,
                                 "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                                 "matching_tables": list(tables), "schema_revision_matches": True}
            REPORT.parent.mkdir(exist_ok=True)
            REPORT.write_text(json.dumps({
                "checked_at": datetime.now(UTC).isoformat(), "database": "iotsense_phase2",
                "port": 55432, "capture": capture.name, "frames_submitted": len(frames),
                "room_id": room_id, "http_login": True, "http_provisioning": True,
                "http_replay": True, "http_duplicate_retry": True,
                "durable_outbox_restart": True, "acknowledged_replay_suppressed": True,
                "exact_raw_values_in_postgresql": True, "revoked_key_rejected": True,
                "persisted_event_count": len(frames) * 2,
                "physical_serial_deferred": True,
                "backup_restore": backup_result,
            }, indent=2))
            print(f"Isolated PostgreSQL HTTP integration passed for {len(frames)} recorded frames")
        engine.dispose()
    finally:
        if api is not None:
            api.terminate()
            api.wait(timeout=15)
        if log is not None:
            log.close()
        if started_database:
            postgres("pg_ctl", "-D", str(DATA), "-m", "fast", "-w", "stop")


if __name__ == "__main__":
    main()
