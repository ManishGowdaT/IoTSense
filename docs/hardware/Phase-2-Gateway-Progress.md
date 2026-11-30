# Phase 2 progress: USB gateway core

Implemented files:

- `gateway/telemetry.py`: strict mapping from the current ESP32 JSON event to backend telemetry observations.
- `gateway/outbox.py`: atomic SQLite spool, crash-safe monotonic backend sequence, source-event replay ledger, FIFO retries and no-drop full-queue behavior.
- `gateway/run.py`: USB serial reader and authenticated API sender with bounded requests, HTTPS for remote hosts, redirect refusal and capped exponential retry.
- `gateway/requirements.txt` and `gateway/README.md`: optional USB dependency and setup instructions.
- `backend/app/api/telemetry.py`: authenticated sequence-baseline endpoint for a first-time gateway spool; `backend/openapi.yaml` updated.

Behavior:

- MQ raw ADC counts are preserved and labelled `uncalibrated`; relative indices are separate observations.
- BME units convert hPa to Pa and kOhm to Ohm exactly once. Missing BME values stay null with `missing` quality.
- Simulated records and unknown firmware device IDs are rejected from the live path.
- Original ESP32 boot ID, per-boot sequence and uptime remain in observation metadata. Gateway API sequence is monotonically allocated and survives device/process restarts.
- Exact event replay is deduplicated even after its outbox row is acknowledged; changed content for a prior boot/sequence is rejected.
- Credentials are read from the process environment and never stored in the outbox or logged.
- The gateway records gateway receipt time. It does not claim ESP32 clock synchronization.

Checks: 14 gateway tests pass, covering mapping, replay-safe outbox, environment validation, HTTPS restrictions, API request construction, and first-run sequence sync. Six backend tests pass, including an in-memory SQLite persistence integration that runs the real mapper output through the real ingestion service and verifies exact MQ counts, quality, authentication, idempotency, and out-of-order rejection. Python compilation, generated OpenAPI route check, frontend's 13 tests and production build pass.

The database integration uses a temporary in-memory SQLite schema; it does not validate PostgreSQL migrations or the deployed HTTP server. No PostgreSQL database was started, migrated or modified. The local COM/API process has not been run. Live acceptance remains pending a provisioned API device, running migrated backend, installed `pyserial`, and physical ESP32.

Known operating limit: the backend rejects excessively old observed timestamps. After an outage longer than the configured replay window, queued telemetry remains preserved but will need operator review rather than being silently discarded.
