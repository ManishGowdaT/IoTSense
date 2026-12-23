"""Run the isolated integration database, API and live frontend until Ctrl+C."""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from phase2_integration import DATA, HIDDEN, STATE, postgres  # noqa: E402


def check_services(processes):
    for name, process in processes:
        if process.poll() is not None:
            raise RuntimeError(f"{name} exited with code {process.returncode}. See output/phase3-service logs.")


def occupied_ports(api_port=58000, web_port=4174):
    busy = []
    for port in (api_port, web_port):
        with socket.socket() as probe:
            probe.settimeout(1)
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                busy.append(port)
    return busy


def main() -> None:
    if not STATE.exists():
        raise SystemExit("Run tools/phase2_integration.py first to provision the isolated workspace.")
    configuration = json.loads(STATE.read_text())
    complete = "--all" in sys.argv
    api_port, web_port, db_port = (58001, 4175, 55433) if complete else (58000, 4174, 55432)
    api = f"http://127.0.0.1:{api_port}"
    dashboard = f"http://127.0.0.1:{web_port}/app/dashboard"
    busy = occupied_ports(api_port, web_port)
    if busy:
        import httpx
        if len(busy) == 2:
            try:
                with httpx.Client(timeout=3, trust_env=False) as client:
                    ready = client.get(f"{api}/api/v1/ready")
                    frontend = client.get(dashboard)
                    key = client.get(f"{api}/api/v1/telemetry/sequence",
                                     headers={"X-Device-Key": configuration.get("device_key", "")})
                    if ready.status_code == frontend.status_code == key.status_code == 200 and "IoTSense" in frontend.text:
                        print(f"IoTSense is already running at {dashboard}")
                        return
            except httpx.HTTPError:
                pass
        raise SystemExit(f"Ports already occupied: {busy}. Stop the conflicting service before restarting IoTSense.")
    environment = {
        **os.environ,
        "DATABASE_URL": "postgresql+psycopg://phase2_operator:"
                        + configuration["database_password"] + f"@127.0.0.1:{db_port}/iotsense_phase2",
        "APP_ENV": "test", "SECURE_COOKIES": "false", "CORS_ORIGINS": "[]",
        "VITE_DATA_MODE": "live", "VITE_BACKEND_ORIGIN": api,
    }
    if complete:
        import webbrowser
        from serial.tools import list_ports
        environment.setdefault("EXTERNAL_WEATHER_ENABLED", "true")
        environment.setdefault("EXTERNAL_ENVIRONMENT_FACILITY_ID", "65a35cd1-557e-4241-b53c-d0c5b877b6a9")
    processes = []
    logs = []
    started_database = False
    try:
        try:
            postgres("pg_ctl", "-D", str(DATA), "status")
            # Reuse only the database belonging to this workspace.
            actual = int((DATA / "postmaster.pid").read_text().splitlines()[3])
            environment["DATABASE_URL"] = environment["DATABASE_URL"].replace(f":{db_port}/", f":{actual}/")
        except subprocess.CalledProcessError as exc:
            if exc.returncode != 3:
                raise
            postgres("pg_ctl", "-D", str(DATA), "-l", str(ROOT / "output/phase2-postgres.log"),
                     "-o", f"-h 127.0.0.1 -p {db_port}", "-w", "start")
            started_database = True
        print("Checking database migrations...", flush=True)
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                       cwd=ROOT / "backend", env=environment, check=True,
                       timeout=120, creationflags=HIDDEN)
        commands = [
            ([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(api_port)], ROOT / "backend"),
            ([str(ROOT / "frontend/node_modules/.bin/vite.cmd"), "--host", "127.0.0.1",
              "--port", str(web_port), "--strictPort", "--configLoader", "runner"], ROOT / "frontend"),
        ]
        for index, (command, directory) in enumerate(commands):
            log = (ROOT / f"output/phase3-service-{index}.log").open("a")
            logs.append(log)
            processes.append((("API", "Frontend")[index], subprocess.Popen(
                command, cwd=directory, env=environment,
                stdout=log, stderr=log, creationflags=HIDDEN)))
        import httpx
        with httpx.Client(base_url=api, timeout=5, trust_env=False) as client:
            for _ in range(40):
                check_services(processes)
                try:
                    if (client.get("/api/v1/ready").status_code == 200
                            and client.get(dashboard).status_code == 200):
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.25)
            else:
                raise RuntimeError("API or frontend readiness timed out. See output/phase3-service logs.")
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
        check_services(processes)
        print(f"Integrated workspace {dashboard}", flush=True)
        print("Login credentials are in secrets/phase2-integration.json. Press Ctrl+C to stop.", flush=True)
        gateway = None
        if complete:
            webbrowser.open(dashboard)
            print("Waiting for the ESP32 USB bridge. You can plug it in at any time.", flush=True)
        while True:
            check_services(processes)
            if complete and gateway is None:
                ports = [p.device for p in list_ports.comports() if p.vid == 0x10C4 and p.pid == 0xEA60]
                port = environment.get("IOTSENSE_SERIAL_PORT") or ("COM13" if "COM13" in ports else ports[0] if len(ports) == 1 else None)
                if port:
                    print(f"Starting ESP32 gateway on {port}", flush=True)
                    gateway = subprocess.Popen([sys.executable, "-m", "gateway.run"], cwd=ROOT, env={
                        **environment, "IOTSENSE_API_URL": api, "IOTSENSE_SERIAL_PORT": port,
                        "IOTSENSE_FIRMWARE_VERSION": "unknown",
                        "IOTSENSE_DEVICE_KEY": configuration["device_key"],
                        "IOTSENSE_OUTBOX_PATH": str(ROOT / "secrets" / f"gateway-{configuration['device_id']}.sqlite3"),
                    }, creationflags=HIDDEN)
                    processes.append(("USB gateway", gateway))
            time.sleep(1)
    except KeyboardInterrupt:
        print("Stopping IoTSense workspace.", flush=True)
    finally:
        for _, process in reversed(processes):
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
