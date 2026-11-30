"""Run the isolated integration database, API and live frontend until Ctrl+C."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from phase2_integration import DATA, HIDDEN, STATE, postgres  # noqa: E402


def main() -> None:
    if not STATE.exists():
        raise SystemExit("Run tools/phase2_integration.py first to provision the isolated workspace.")
    configuration = json.loads(STATE.read_text())
    environment = {
        **os.environ,
        "DATABASE_URL": "postgresql+psycopg://phase2_operator:"
                        + configuration["database_password"] + "@127.0.0.1:55432/iotsense_phase2",
        "APP_ENV": "test", "SECURE_COOKIES": "false", "CORS_ORIGINS": "[]",
        "VITE_DATA_MODE": "live", "VITE_BACKEND_ORIGIN": "http://127.0.0.1:58000",
    }
    processes = []
    logs = []
    started_database = False
    try:
        try:
            postgres("pg_ctl", "-D", str(DATA), "status")
        except subprocess.CalledProcessError:
            postgres("pg_ctl", "-D", str(DATA), "-l", str(ROOT / "output/phase2-postgres.log"),
                     "-o", "-h 127.0.0.1 -p 55432", "-w", "start")
            started_database = True
        commands = [
            ([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "58000"], ROOT / "backend"),
            ([str(ROOT / "frontend/node_modules/.bin/vite.cmd"), "--host", "127.0.0.1",
              "--port", "4174", "--strictPort", "--configLoader", "runner"], ROOT / "frontend"),
        ]
        for index, (command, directory) in enumerate(commands):
            log = (ROOT / f"output/phase3-service-{index}.log").open("a")
            logs.append(log)
            processes.append(subprocess.Popen(command, cwd=directory, env=environment,
                                               stdout=log, stderr=log, creationflags=HIDDEN))
        import httpx
        with httpx.Client(base_url="http://127.0.0.1:58000", timeout=5) as client:
            for _ in range(40):
                try:
                    if client.get("/api/v1/ready").status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.25)
            else:
                raise RuntimeError("API readiness timed out")
            login = client.post("/api/v1/auth/login", json={
                "email": configuration["login_email"], "password": configuration["login_password"]})
            login.raise_for_status()
            key_check = client.get("/api/v1/telemetry/sequence", headers={
                "X-Device-Key": configuration.get("device_key", "")})
            if key_check.status_code == 401:
                rooms = client.get("/api/v1/washrooms/live")
                rooms.raise_for_status()
                room = next(item for item in rooms.json()["items"] if item["name"] == "North Wing · Washroom 1")
                device = client.post("/api/v1/devices", headers={
                    "X-CSRF-Token": client.cookies.get("iotsense_csrf", "")}, json={
                    "name": "ESP32 live integration", "washroom_id": room["washroom_id"],
                    "expected_sensor_keys": ["mq135", "mq3", "bme680"]})
                device.raise_for_status()
                configuration["device_key"] = device.json()["device_key"]
                configuration["device_id"] = device.json()["device"]["id"]
                STATE.write_text(json.dumps(configuration))
            else:
                key_check.raise_for_status()
        print("Integrated workspace http://127.0.0.1:4174/app/dashboard", flush=True)
        print("Login credentials are in secrets/phase2-integration.json. Press Ctrl+C to stop.", flush=True)
        while all(process.poll() is None for process in processes):
            time.sleep(1)
        raise RuntimeError("An integration service stopped. Inspect output/phase3-service-*.log.")
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                # taskkill closes the Vite cmd child tree on Windows.
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=HIDDEN)
        for log in logs:
            log.close()
        if started_database:
            postgres("pg_ctl", "-D", str(DATA), "-m", "fast", "-w", "stop")


if __name__ == "__main__":
    main()
