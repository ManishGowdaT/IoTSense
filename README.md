# IoTSense

IoTSense is a washroom monitoring and facility-operations prototype with a React demo, ESP32 serial input, and a separate FastAPI/PostgreSQL backend.

## Current demo

The frontend demo runs without the backend or a database. It shows sample operational workflows and can read MQ-3 and MQ-135 readings from an ESP32 over USB serial in Chrome or Edge. The direct USB view can show physical BME680 measurements when available; its optional demo fallback is explicitly labeled. Serial readings remain in the browser session and are not persisted by direct browser USB mode.

MQ readings are raw/relative sensor values, not calibrated concentrations or ppm. The prototype score is an estimate, not a hygiene certification or proof of cleaning.

### Run the frontend

Requirements: Node.js 20.19+ or 22.12+, and npm.

```powershell
npm --prefix .\frontend ci
npm --prefix .\frontend run demo
```

Open the local URL printed by Vite. See [frontend setup and ESP32 instructions](frontend/README.md) for board setup, supported browser behavior, and demo limitations.

## Backend foundation

The backend includes PostgreSQL migrations, session authentication, device provisioning, telemetry ingestion, persisted washroom/history/analytics views, and cleaning-task/incident APIs. A local USB gateway can forward readings for persistence; direct browser USB is session-only. The backend is not required for the frontend walkthrough. Production deployment and direct ESP32 Wi-Fi/HTTPS remain separate work. See [backend setup](backend/README.md).

## Repository structure

- `frontend/` — React/Vite demo application.
- `firmware/esp32/` — ESP32 serial sketch used by the demo.
- `backend/` — FastAPI service, SQLAlchemy models, migrations, and API specification.
- `gateway/` — local USB serial gateway and durable outbox.
- `backend/openapi.yaml` — API contract.

## Active engineering roadmap

The active roadmap has phases 0–12: [IoTSense complete phase-wise plan](docs/audits/IoTSense_Complete_Phase_Wise_Implementation_Plan.md). See the [Phase 0 acceptance record](docs/phase-0/Phase-0-Acceptance-Record.md), [baseline inventory](docs/phase-0/baseline-inventory.json), [phase status crosswalk](docs/phase-0/phase-status-crosswalk.md), and [requirements traceability](docs/phase-0/source-to-requirement-traceability.md). Older roadmap and Phase 0–1 review documents are historical; their phase numbering differs from the active plan.

## Development checks

Frontend:

```powershell
npm --prefix .\frontend ci
npm --prefix .\frontend test
npm --prefix .\frontend run build
```

Backend setup and checks are documented in [backend/README.md](backend/README.md). Backend development dependencies are listed in `backend/pyproject.toml`.

## Data integrity

Live hardware, simulated sensor values, and sample fixtures must remain distinguishable in the UI and exports. MQ sensors are not calibrated gas analyzers; do not label their output as ppm. Do not describe the prototype score as a certified hygiene measurement or claim that sensor readings prove a surface is clean.
