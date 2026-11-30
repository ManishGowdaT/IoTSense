"""Start the existing gateway with private isolated-workspace configuration."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", required=True)
    parser.add_argument("--firmware-version", required=True)
    arguments = parser.parse_args()
    configuration = json.loads((ROOT / "secrets/phase2-integration.json").read_text())
    os.environ.update({
        "IOTSENSE_API_URL": "http://127.0.0.1:58000",
        "IOTSENSE_SERIAL_PORT": arguments.port,
        "IOTSENSE_FIRMWARE_VERSION": arguments.firmware_version,
        "IOTSENSE_DEVICE_KEY": configuration["device_key"],
        "IOTSENSE_OUTBOX_PATH": str(ROOT / "secrets" / f"gateway-{configuration['device_id']}.sqlite3"),
    })
    from gateway.run import main as run_gateway
    run_gateway()


if __name__ == "__main__":
    main()
