# Integration Phase 0 — contracts and startup

Prepared 7 November 2026. This increment implements Phase 0 of the full integration plan.

## Operating modes

| Mode | Frontend setting | Acquisition owner | Storage and score |
|---|---|---|---|
| Direct USB bench | VITE_DATA_MODE=sample | Browser Web Serial | In-memory session and prototype estimate |
| Sample scenarios | VITE_DATA_MODE=sample or simulation, USB disconnected | Existing fixture workspace | Labelled local examples |
| Integrated live | VITE_DATA_MODE=live | Python gateway | PostgreSQL readings and backend score evidence |

Sample and simulation settings currently use the same prototype workspace. The USB path is accessed through Connect ESP32 within that workspace. BME demo inputs are off by default and explicitly selected before connection. The integrated API branch is PersistedWorkspace. Consolidating its API data into the established screens belongs to Phase 3.

Only one process can own a serial port. Release browser USB and Arduino Serial Monitor before starting the gateway. Integrated live pages poll persisted APIs. Frontend mode settings are read at build/start time, so changing an environment variable requires a fresh build or Vite restart.

## Windows startup

Run the read-only preflight from the project root. It reports dependencies and serial discovery in USB mode. Live mode checks API/database readiness and whether gateway configuration variables are set in the current terminal. Credential values are never printed. It does not open a serial port, so it cannot establish that a detected port is free.

```powershell
& ./tools/Test-IoTSenseSetup.ps1 -Mode usb
cd frontend
$env:VITE_DATA_MODE = 'sample'
npm run demo
```

Open the URL printed by Vite, normally http://localhost:4173/app/dashboard. Leave BME demo inputs unchecked for physical verification and select the device using Connect ESP32.

For integrated live mode, first prepare the isolated PostgreSQL database and provision the device during Phase 2. Start FastAPI from a separate terminal with the configured backend environment.

```powershell
cd backend
./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In the gateway terminal, configure the device key, COM port and actual uploaded firmware version using the gateway README. Run the preflight and gateway from the project root.

```powershell
& ./tools/Test-IoTSenseSetup.ps1 -Mode live
./backend/.venv/Scripts/python.exe -m gateway.run
```

Start the frontend from a third terminal.

```powershell
cd frontend
$env:VITE_DATA_MODE = 'live'
$env:VITE_BACKEND_ORIGIN = 'http://127.0.0.1:8000'
npm run demo
```

Use the persisted workspace login with a provisioned user. Existing local files remain authoritative. Configure service credentials separately from frontend variables. Vite server and preview both proxy /api to the configured backend origin. Invalid data mode values now fail during startup/build.

## Observation contract

| Field or concept | Required behavior |
|---|---|
| MQ raw ADC | Original integer in 0–4095, preserved by parser, gateway and API |
| Calibrated mV | Separate calibrated conversion, labelled independently from nominal raw-count voltage |
| Averaged raw/mV | Separate 16-sample means, retained in observation metadata |
| Boot identity | Current firmware uses 32 hex characters, gateway accepts legacy 1–32 hex identities |
| Sequence | Firmware sequence per boot, durable gateway sequence for backend ingestion |
| Environment validity | Independent temperature/RH/pressure validity, retained when gas fails |
| Gas validity | Requires positive resistance plus physical gas-valid and heater-stable flags |
| Unit mapping | Firmware hPa → API Pa and firmware kOhm → API Ohm once in gateway |
| Source | Physical gateway submissions are live_hardware, simulated submissions are rejected |
| Missing/invalid | Explicit null and quality at API boundaries, no implicit physical sample substitution |
| Freshness | Direct USB current display expires after ten seconds, backend uses its configured freshness policy |
| Receipt time | Browser/gateway/server timestamps describe their respective receipt boundary |
| Score | Direct USB estimate and persisted backend algorithm remain separately identified |

Backend score policy requires approved calibration and reviewed bands. Unknown score is a valid result when those prerequisites are missing. Historical acquisition source is retained even after a reading becomes stale for current display.

## Phase 0 verification and outstanding gates

Verify frontend tests/build, gateway tests, backend tests, YAML parsing and focused static checks. Replay the saved physical capture through both parsers and compare raw values, independent environmental quality and unit conversions.

The preflight is a software diagnostic. PostgreSQL setup/migration, provisioned gateway ingestion, authenticated live browser acceptance and production recovery belong to subsequent integration phases. Physical heater acceptance remains tracked in the Phase 1 validation record.

Firmware source currently contains a 300 C / 100 ms heater trial. Its compile passed and upload was blocked by port ownership. Build identity must be checked before any later flash. The last observed physical recovery used the prior profile with automatic heater-off recovery. CI pins ESP32 3.3.12, Adafruit BME680 2.0.6, Unified Sensor 1.1.15 and BusIO 1.17.4.


### Local verification

The direct PowerShell invocation above passed in USB mode and correctly returned a failure with actionable readiness/configuration messages in live mode. A separate Windows PowerShell process blocked the script under its execution policy. Use the permitted current PowerShell session or follow the local script policy rather than changing machine policy. Frontend/firmware tests passed (26), gateway tests passed (16), and the frontend production build passed. The live preflight found the API/database unavailable and gateway variables unset in this terminal. Those are Phase 2 setup dependencies.
Backend tests passed from the documented backend working directory (37 passed, one Redis integration test skipped). A root-invoked run stalled and was stopped before retrying from backend. Focused Ruff and diff checks passed. Invalid VITE_DATA_MODE was rejected during build as expected. No database migration, provisioning, serial capture or firmware upload was performed in this increment.

Phase 0 software contract/startup preparation is complete. Phase 2 must establish the isolated database, active API and provisioned gateway credentials before persisted integration acceptance can proceed.
