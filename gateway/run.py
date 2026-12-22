"""USB-to-IoTSense API gateway runner (local serial input, authenticated delivery)."""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from http.client import HTTPResponse
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .outbox import OutboxError, TelemetryOutbox
from .telemetry import DEVICE_ID, TelemetryMappingError

LOG = logging.getLogger("iotsense.gateway")
MAX_SERIAL_LINE = 16_384
SERIAL_RETRY_INITIAL_SECONDS = 1.0
SERIAL_RETRY_MAX_SECONDS = 30.0


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req: Request, fp: HTTPResponse, code: int, msg: str, headers: Any, newurl: str):
        return None


def _configuration() -> tuple[str, str, str, str, Path]:
    api_base = os.environ.get("IOTSENSE_API_URL", "http://127.0.0.1:8000").rstrip("/")
    key = os.environ.get("IOTSENSE_DEVICE_KEY", "").strip()
    port = os.environ.get("IOTSENSE_SERIAL_PORT", "").strip()
    version = os.environ.get("IOTSENSE_FIRMWARE_VERSION", "unknown")
    configured_spool = os.environ.get("IOTSENSE_OUTBOX_PATH")
    spool = Path(configured_spool) if configured_spool else Path.home() / ".iotsense" / "gateway.sqlite3"
    parsed = urlparse(api_base)
    local_hosts = {"localhost", "127.0.0.1", "::1"}
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.path not in {"", "/"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("IOTSENSE_API_URL must be an http(s) origin")
    if parsed.scheme != "https" and parsed.hostname not in local_hosts:
        raise ValueError("Use HTTPS when the API is not on this computer")
    if len(key) < 32 or len(key) > 256:
        raise ValueError("Set IOTSENSE_DEVICE_KEY to the provisioned device key (32-256 characters)")
    if not port:
        raise ValueError("Set IOTSENSE_SERIAL_PORT, for example COM13")
    if not version.strip() or len(version.strip()) > 64:
        raise ValueError("Set IOTSENSE_FIRMWARE_VERSION to the uploaded sketch version")
    return api_base, key, port, version.strip(), spool


def _request_json(url: str, key: str, *, payload: dict[str, object] | None = None, timeout: float = 5) -> dict[str, Any]:
    data = None if payload is None else json.dumps(payload, separators=(",", ":"), allow_nan=False).encode("utf-8")
    headers = {"X-Device-Key": key, "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = Request(url, data=data, headers=headers, method="GET" if data is None else "POST")
    with build_opener(NoRedirect).open(request, timeout=timeout) as response:
        if response.status not in ({200} if data is None else {202}):
            raise RuntimeError(f"API returned unexpected HTTP status {response.status}")
        parsed = json.loads(response.read(65_537))
        if not isinstance(parsed, dict):
            raise RuntimeError("API returned a non-object JSON response")
        return parsed


def _seed_sequence(api_base: str, key: str, outbox: TelemetryOutbox) -> None:
    if outbox.sequence_initialized():
        return
    state = _request_json(f"{api_base}/api/v1/telemetry/sequence", key)
    if not isinstance(state.get("latest_sequence"), (int, type(None))):
        raise RuntimeError("API sequence response is invalid")
    latest = state["latest_sequence"]
    next_sequence = 0 if latest is None else latest + 1
    if next_sequence > 2_147_483_647:
        raise RuntimeError("Device sequence range is exhausted")
    outbox.initialize_sequence(next_sequence)


def _serial_reader(
    port_name: str,
    firmware_version: str,
    outbox: TelemetryOutbox,
    stop: threading.Event,
    errors: list[str],
) -> None:
    try:
        import serial  # type: ignore[import-not-found]
    except ImportError:
        LOG.error("pyserial is required; install with: py -3 -m pip install -r gateway/requirements.txt")
        errors.append("pyserial is not installed")
        stop.set()
        return

    retry_seconds = SERIAL_RETRY_INITIAL_SECONDS
    while not stop.is_set():
        try:
            with serial.Serial(port_name, 115200, timeout=1, write_timeout=1) as port:
                LOG.info("USB serial open on %s at 115200 baud; waiting for %s", port_name, DEVICE_ID)
                while not stop.is_set():
                    raw = port.read_until(b"\n", MAX_SERIAL_LINE + 1)
                    while raw and not raw.endswith(b"\n") and len(raw) <= MAX_SERIAL_LINE and not stop.is_set():
                        raw += port.read_until(b"\n", MAX_SERIAL_LINE + 1 - len(raw))
                    if not raw:
                        continue
                    retry_seconds = SERIAL_RETRY_INITIAL_SECONDS
                    if len(raw) > MAX_SERIAL_LINE:
                        LOG.warning("Discarded oversized USB serial line")
                        while not raw.endswith(b"\n") and not stop.is_set():
                            raw = port.readline(MAX_SERIAL_LINE + 1)
                            if not raw:
                                continue
                        continue
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line.startswith("{"):
                        continue  # Human-readable diagnostics are not telemetry events.
                    try:
                        event = json.loads(line)
                        if not isinstance(event, dict):
                            raise TelemetryMappingError("serial JSON value is not an object")
                        if event.get("type") == "startup_error":
                            LOG.warning("ESP32 startup diagnostic: %r", str(event.get("code"))[:100])
                            continue
                        sequence, inserted = outbox.enqueue(event, firmware_version=firmware_version)
                        if inserted:
                            LOG.info("Queued ESP32 reading as backend sequence %d", sequence)
                    except (json.JSONDecodeError, TelemetryMappingError, OutboxError, ValueError) as exc:
                        LOG.warning("Rejected USB telemetry record: %s", exc)
        except serial.SerialException as exc:
            if stop.is_set():
                break
            LOG.warning("USB serial %s unavailable (%s); retrying in %.0fs", port_name, exc, retry_seconds)
            stop.wait(retry_seconds)
            retry_seconds = min(retry_seconds * 2, SERIAL_RETRY_MAX_SECONDS)
        except Exception as exc:
            LOG.exception("USB serial reader stopped unexpectedly")
            errors.append(f"serial reader failed: {exc}")
            stop.set()
            return


def _sender(api_base: str, key: str, outbox: TelemetryOutbox, stop: threading.Event, errors: list[str]) -> None:
    retry_seconds = 1.0
    try:
        while not stop.is_set():
            pending = outbox.pending(limit=1)
            if not pending:
                stop.wait(0.2)
                continue
            item = pending[0]
            sequence = item["sequence"]
            try:
                outbox.mark_attempt(sequence)
                receipt = _request_json(f"{api_base}/api/v1/telemetry", key, payload=item["payload"])
                if receipt.get("sequence") != sequence:
                    raise RuntimeError("API receipt sequence did not match the queued event")
                outbox.acknowledge(sequence)
                retry_seconds = 1.0
                LOG.info("API accepted backend sequence %d", sequence)
            except (HTTPError, URLError, TimeoutError, OSError, RuntimeError, ValueError) as exc:
                status = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else str(exc)
                LOG.warning("Delivery for sequence %d failed (%s); retrying in %.0fs", sequence, status, retry_seconds)
                stop.wait(retry_seconds)
                retry_seconds = min(retry_seconds * 2, 60.0)
    except Exception as exc:
        LOG.exception("Gateway sender stopped unexpectedly")
        errors.append(f"sender failed: {exc}")
        stop.set()


def main() -> int:
    logging.basicConfig(level=os.environ.get("IOTSENSE_LOG_LEVEL", "INFO").upper(),
                        format="%(asctime)s %(levelname)s %(message)s")
    try:
        import serial  # noqa: F401  # Check the optional gateway dependency before threads start.
        api_base, key, port, version, spool_path = _configuration()
        outbox = TelemetryOutbox(spool_path)
        _seed_sequence(api_base, key, outbox)
    except (ValueError, OSError, RuntimeError, HTTPError, URLError, TimeoutError) as exc:
        LOG.error("Gateway startup failed: %s", exc)
        return 2
    except ImportError:
        LOG.error("pyserial is required; install with: py -3 -m pip install -r gateway/requirements.txt")
        return 2

    stop = threading.Event()
    errors: list[str] = []
    reader = threading.Thread(target=_serial_reader, args=(port, version, outbox, stop, errors), daemon=True)
    sender = threading.Thread(target=_sender, args=(api_base, key, outbox, stop, errors), daemon=True)
    reader.start()
    sender.start()
    try:
        while reader.is_alive() and sender.is_alive():
            time.sleep(0.5)
    except KeyboardInterrupt:
        LOG.info("Stopping gateway; queued telemetry remains in the local outbox")
    finally:
        stop.set()
        reader.join(timeout=2)
        sender.join(timeout=2)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
