# IoTSense USB gateway (Phase 2)

The local gateway reads newline-delimited JSON from the ESP32 USB serial port, validates/maps it to the authenticated API's observation schema, and stores it in a SQLite outbox before attempting delivery. It does not connect to PostgreSQL directly. Use one gateway process and one outbox per physical device.

## Setup (Windows PowerShell)

From the repository root:

```powershell
py -3 -m pip install -r gateway/requirements.txt
$env:IOTSENSE_API_URL = 'http://127.0.0.1:8000'
$env:IOTSENSE_SERIAL_PORT = 'COM13' # replace with the ESP32 port from Device Manager
# Optional for legacy boards only. Omit unless the uploaded version is verified.
# The board's own firmware_version takes precedence. Otherwise the default is unknown.
$env:IOTSENSE_DEVICE_KEY = '<device key returned once by POST /api/v1/devices>'
py -3 -m gateway.run
```

Keep the key in a protected local environment/secret store; do not put it into source control or the SQLite spool. The API must be running and the device must already be provisioned. The gateway checks the authenticated API sequence high-water mark on first use of an outbox, then stores monotonically increasing backend sequence numbers across ESP32 reboots. It will not reseed an existing spool.

Close Arduino Serial Monitor/Plotter and disconnect the website's Web Serial session before starting the gateway; a COM port can be held by only one program at a time.

The default spool is `%USERPROFILE%\\.iotsense\\gateway.sqlite3`. Override it with `IOTSENSE_OUTBOX_PATH`. The folder should be private to the user account. The serial reader ignores human diagnostic text and accepts only the firmware's JSON telemetry lines.

The gateway uses HTTP only for a loopback API. Remote API URLs must use HTTPS. HTTP redirects are refused so the device key is not forwarded to a different host. Failed API requests remain queued and retry with capped exponential backoff. If the configured COM port is disconnected or unavailable, the gateway retries opening/reading it with interruptible backoff while API delivery continues for readings already queued. Do not delete the outbox while it contains pending readings. If the API rejects a reading as too old after a long outage, the item stays queued and requires operator review.

## Local contract checks

```powershell
py -3 -m unittest discover -s gateway/tests -v
```

These checks do not connect to a COM port or API. Live serial/API acceptance still requires the physical ESP32 and a provisioned backend device.
