# IoTSense

IoTSense is a washroom monitoring and facility-operations prototype with a React demo, ESP32 serial input, and a separate FastAPI/PostgreSQL backend foundation.

## Current demo

The frontend demo runs without the backend or a database. It shows sample operational workflows and can read MQ-3 and MQ-135 readings from an ESP32 over USB serial in Chrome or Edge. BME680 values in the demo are simulated and labeled as such. Serial readings remain in the browser session; this demo does not persist them to the API.

MQ readings are raw/relative sensor values, not calibrated concentrations or ppm. The prototype score is an estimate, not a hygiene certification or proof of cleaning.

### Run the frontend

Requirements: Node.js 20.19+ or 22.12+, and npm.

```powershell
npm --prefix .\frontend ci
npm --prefix .\frontend run demo
```

Open the local URL printed by Vite. See [frontend setup and ESP32 instructions](frontend/README.md) for board setup, supported browser behavior, and demo limitations.

## Backend foundation

The separate FastAPI service includes PostgreSQL migrations, session authentication, device provisioning, telemetry ingestion, health/readiness endpoints, and an OpenAPI specification. It is not required for the frontend walkthrough. See [backend setup](backend/README.md) before running it; use a disposable local development database and the documented environment configuration.

## Repository structure

- `frontend/` — React/Vite demo application.
- `firmware/esp32/` — ESP32 serial sketch used by the demo.
- `backend/` — FastAPI service, SQLAlchemy models, migrations, and API specification.
- `docs/architecture/` — domain and API contract reference.
- `backend/openapi.yaml` — API schema.

## Development checks

Frontend:

```powershell
npm --prefix .\frontend ci
npm --prefix .\frontend run build
```

Backend setup and checks are documented in [backend/README.md](backend/README.md). The backend defines its development dependencies in `backend/pyproject.toml`.

## Data integrity

Live hardware, simulated sensor values, and sample fixtures must remain distinguishable in the UI and exports. MQ sensors are not calibrated gas analyzers; do not label their output as ppm. Do not describe the prototype score as a certified hygiene measurement or claim that sensor readings prove a surface is clean.
