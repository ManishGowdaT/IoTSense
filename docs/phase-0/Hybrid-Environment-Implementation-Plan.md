# IoTSense Option B — Phase 0 audit and implementation roadmap

## Decision and baseline

The user selected Option B: retain the ESP32 MQ-135 and MQ-3 channels and integrate Open-Meteo weather and air quality data. This roadmap governs subsequent hybrid integration phases 0–12. Previous roadmap records remain historical evidence.

Repository baseline: HEAD `5949129`, with existing uncommitted firmware, gateway, backend, frontend and documentation changes. Preserve them. Previous code verification: 93 backend tests passed (2 integration skips), 20 gateway tests passed, 46 frontend/firmware contract tests passed, production build passed and firmware 1.1.0 compiled. These are historical results, not a fresh suite run.

Hardware baseline: ESP32 COM13 previously delivered genuine MQ readings every 10 seconds with firmware 1.1.0. MQ-135 GPIO34 and MQ-3 GPIO35 use voltage dividers. BME680 on GPIO21/22 previously responded at 0x77 in position 1 but produced repeated suspect environmental values and zero gas resistance. Subsequent positions and position 1 retest failed detection. The current firmware uses 0x76. Leave BME680 unavailable until independently verified. Current runtime probe found no serial ports and no API listener at 127.0.0.1:8000; end-to-end runtime acceptance remains pending.

## Public provider verification

Both HTTPS endpoints returned genuine current model data during the Phase 0 probe (2026-12-22 provider timestamps). Bengaluru coordinates 12.9716, 77.5946 are provisional until the facility location is confirmed.

| Provider | Requested fields | Observed response | Provider interval |
|---|---|---|---|
| Weather | temperature_2m, relative_humidity_2m, surface_pressure | 27.2 °C, 35%, 914.2 hPa at 16:45 Asia/Kolkata | 900 s |
| Air quality | pm2_5, pm10, carbon_monoxide, nitrogen_dioxide, sulphur_dioxide, ozone, us_aqi | 22.2, 28.6, 376, 10.8, 6.6, 109 µg/m³; US AQI 118 at 11:00 GMT | 3600 s |

These values are evidence of endpoint availability only. They are not stored as washroom sensor observations.

- Weather endpoint: https://api.open-meteo.com/v1/forecast
- Air quality endpoint: https://air-quality-api.open-meteo.com/v1/air-quality
- Documentation: https://open-meteo.com/en/docs and https://open-meteo.com/en/docs/air-quality-api
- Usage terms: https://open-meteo.com/en/terms

Use UTC ISO timestamps or Unix time throughout ingestion. Preserve provider timestamp, retrieval timestamp, units, grid coordinates and facility association. Poll weather every 300 seconds and air quality every 900 seconds; polling does not increase underlying provider resolution. Open-Meteo provides modeled outdoor conditions. It cannot provide BME680 resistance or measured indoor VOC.

## Dependency inventory

| Component | Current relevant files | Required change |
|---|---|---|
| Firmware | firmware/esp32/IoTSenseLive.ino; diagnostics/BmePosition | Optional BME acquisition; preserve MQ raw counts, independent ADC mV/averages, boot IDs and interval |
| USB gateway | gateway/run.py, telemetry.py, outbox.py | Accept MQ-only frames and explicit missing BME fields; preserve deduplication and sequence continuity |
| Device registration | backend/app/api/devices.py | Support existing sensor inventory without fabricated online BME status |
| Backend configuration | backend/app/core/config.py, backend/.env.example | Validated opt-in provider settings and facility coordinates |
| Database | backend/app/models/entities.py; existing migrations | Dedicated facility environmental observations with provider attribution and idempotent time keys |
| Live APIs | backend/app/api/telemetry.py, washrooms.py, dashboard.py | Keep device observations intact; expose facility context separately in scoped responses |
| Scoring | backend/app/services/scoring.py, rules_v1.py, fusion_v1.py | Existing calibrated MQ rule is the starting point; preserve historical algorithm versions and approval gates |
| Operations and research | backend/app/api/operations.py, analytics.py, research.py, notifications.py | Maintain provenance in histories, exports, alerts and cleaning evidence; external context cannot independently trigger local contamination conclusions |
| Production frontend | frontend/src/features/live/PersistedWorkspace.tsx | Reuse environmental cards, histories and status components; compact accurate source label |
| Legacy frontend | frontend/src/App.tsx, features/live/weather.ts, serial.ts, hygiene.ts, LiveWorkspace.tsx | Old weather helper exists in the browser prototype; avoid a second polling authority or simulated fallback in live mode |
| Tests | backend/tests, gateway/tests, frontend/tests, firmware/esp32/tests | Regression coverage, provider contract fixtures, live smoke verification |

## Data contract and implementation decisions

- External observations are facility context with explicit provider identity and modeled outdoor scope. Do not write them into a physical device event or assign them to a BME680 sensor identity.
- Model separate metric identifiers for PM2.5, PM10, CO, NO2, SO2, O3 and US AQI; preserve units. Weather surface pressure is hPa, or convert exactly by multiplying by 100 for a Pa representation.
- Use independently timestamped current values, a unique provider/facility/metric/time key and bounded retry. Retain last known values with explicit stale status. A provider outage must not interrupt physical acquisition. Cache and refresh per facility, not per browser poll.
- Keep location configuration server-side. Use fixed allowlisted provider hosts, bounded HTTP timeouts and response validation. No credentials in frontend or Git. Confirm non-commercial use conditions.
- Use existing calibrated MQ-135 score rule after verifying calibration and approval. Proposed classification thresholds are 80 and 50; no operational score for uncalibrated measurements. MQ-3 is possible cleaning-agent response, not proof of cleaning. External humidity, modeled pollutants and AQI are contextual rather than indoor contamination inputs.
- Preserve the existing UI and navigation. Display external readings in existing cards with concise source and age labels. The BME680 gas channel remains unavailable. Historical research exports retain original source and algorithm version.

## Phase sequence and acceptance gates

Per user instruction, complete software work first in every phase. Compile and run applicable software checks before connecting the ESP32. Perform firmware uploads and physical connection checks at the end of the phase when the user has connected the device; record any pending physical gate explicitly. Commit completed phase changes to main and push to origin/main after each phase. Preserve unrelated uncommitted changes and existing data.

| Phase | Scope | Gate |
|---|---|---|
| 0 | Audit, provider probes, baseline and roadmap | Dependency inventory and documented provider responses; runtime unavailable recorded |
| 1 | MQ-only firmware and gateway compatibility | Compile; parser contracts and genuine hardware frames when available |
| 2 | Weather client | Valid UTC timestamps, units, retries and live provider response |
| 3 | Air quality client | Valid modeled pollutant data, units and independent refresh |
| 4 | Unified acquisition contracts | Explicit source, freshness, missing and error states; independent acquisition |
| 5 | Database persistence | Additive migration tested on disposable database; deduplication and tenant scoping |
| 6 | Revised hygiene evaluation | Versioned local MQ rules, calibrated anchors and approved bands; no external substitution |
| 7 | Cause identification | Evidence-based local gas and external context descriptions |
| 8 | Cleaning detection and recovery | MQ response trends and independent inspection; missing evidence remains unknown |
| 9 | Alerts and notifications | Sustained calibrated deterioration, deduplicated incidents and source health |
| 10 | Frontend integration | Existing pages, histories, exports, source labels and status consistent |
| 11 | Recovery | Reconnect USB, retry HTTP, preserve outbox, resume after restart |
| 12 | Final acceptance | Full software suite, production build, firmware compile, genuine hardware acceptance and updated research report |

## Phase 0 outcome

Planning and provider validation complete. Runtime baseline availability, facility coordinates, physical ADC safety/calibration, score-band approval and field research acceptance remain open. No firmware upload, migration, external ingestion or score changes were performed in this phase. Proceed to Phase 1 next.

## Phase 1 outcome

MQ-only firmware 1.2.0 and gateway compatibility implemented. Compilation and 68 contract tests passed. Physical upload and telemetry acceptance remain pending because no COM port was detected. See [Phase 1 record](../phase-1/Hybrid-MQ-Acquisition-Record.md).

## Phase 2 outcome

The backend Open-Meteo weather client and focused regression tests are implemented. The client validates units, interval, source timestamps, ranges, response size and provider host, and labels the result as modeled outdoor facility context. Provider retrieval is opt-in and is not connected to ESP32 telemetry, the database, API routes, UI or hygiene scoring. Changed-file Ruff checks and the backend suite passed (105 passed, 2 skipped, 19 subtests). A repo-wide Ruff invocation surfaced 171 pre-existing findings in unrelated files. A fresh smoke fetch through the new client remains pending because DNS resolution is unavailable in the current sandbox. See [Phase 2 record](../phase-2/Weather-Client-Record.md).

## Phase 3 outcome

The independent Open-Meteo Air Quality API client and focused tests are implemented. Seven modeled metrics preserve their provider units, timestamps, facility/grid coordinates and source scope. Per-metric missing/invalid values remain empty. The independent 900-second refresh setting is defined for Phase 4 scheduling. No API, persistence, UI, telemetry or scoring integration is performed in this phase. A live smoke request through this client remains pending because sandbox DNS is unavailable. See [Phase 3 record](../phase-3/Air-Quality-Client-Record.md).

## Phase 4 outcome

Added `environment-context-v1` in-memory states and independent app-lifespan poll loops, opt-in behind `EXTERNAL_WEATHER_ENABLED`. Weather and air quality retain separate timestamps, scopes, statuses and cached successful values. Provider errors do not block the other source or API event loop. Six focused tests and changed-file Ruff checks passed. The backend suite passed (124 passed, 2 skipped, 19 subtests). No public route, database persistence, frontend integration or scoring change is included. See [Phase 4 record](../phase-4/Environment-Context-Contract-Record.md).

## Phase 5 outcome

Added migration `0008_facility_environment_observations`, a separate facility-context model, and idempotent tenant-scoped persistence. Automatic persistence requires an explicit facility UUID and external context opt-in. Sixteen focused tests and changed-file Ruff checks passed. The backend suite passed (134 passed, 2 skipped, 19 subtests). The PostgreSQL upsert compiles and Alembic generated SQL through head, but live PostgreSQL upgrade/rollback validation remains pending because Docker Desktop is unavailable and no local PostgreSQL process is running. No application database was touched. See [Phase 5 record](../phase-5/Environment-Persistence-Record.md).

## Phase 6 outcome

The existing `hygiene-v1` remains the local calibrated MQ-135 scorer. It uses explicit sensor calibration approval and versioned score bands; external modeled context is not a score input. Boolean telemetry values are now rejected before numeric coercion and the scorer rejects booleans/non-numeric runtime values. Regression tests verify outside-context rows cannot influence the score. Changed-file Ruff checks and 17 focused tests passed; the full backend suite passed (136 passed, 2 skipped, 19 subtests). The current local configuration has no approved score bands, so numeric score acceptance remains pending calibration and review. See [Phase 6 record](../phase-6/Hybrid-Hygiene-Evaluation-Record.md).

## Phase 7 outcome

Added conservative cause identification to the organization-scoped live washroom response. Local MQ-135 indicators require fresh physical readings and an explicitly approved calibration. MQ-3 remains an unvalidated response signal. Persisted Open-Meteo values are separately labeled as modeled outdoor context and cannot establish indoor conditions or influence causes, scores, alerts, or cleaning evidence. Data-quality states remain explicit. Focused tests passed (17); the full backend suite passed (142 passed, 2 skipped, 19 subtests). Ruff passed for the new cause service and its tests. Authenticated PostgreSQL/runtime verification, approved site calibration, provider operation, and physical hardware acceptance remain pending. See [Phase 7 hybrid record](../phase-7/Hybrid-Cause-Identification-Record.md).

## Phase 8 outcome

Added MQ-135 relative-response trend evidence around independent cleaning confirmations to the existing cleaning recovery response. A trend requires at least three valid, approved-calibration, physical MQ-135 samples within five minutes on each side of a confirmed inspection. Insufficient, simulated, invalid, or uncalibrated observations remain unknown. The reported trend is not cleaning proof and cannot replace inspection, affect the score, or change ERI. Focused tests passed (13); the full backend suite passed (149 passed, 2 skipped, 19 subtests). Ruff passed for changed Phase 8 code and tests. Live PostgreSQL verification, actual site calibration, browser checks, and physical cleaning-response acceptance remain pending. See [Phase 8 hybrid record](../phase-8/Hybrid-Cleaning-Recovery-Record.md). Proceed to Phase 9 next.

## Phase 9 outcome

Alert evaluation now excludes rejected telemetry and resets pending deterioration continuity when the approved calibration version changes. Existing behavior requires accepted physical MQ-135 evidence and approved calibration, sustains deterioration and recovery, deduplicates incidents, and marks stale/missing evidence unavailable without resolving an open alert. Notifications remain tied to newly opened incidents; modeled outdoor context and MQ-3 cannot create alerts. Focused alert/notification tests passed (10); the full backend suite passed (151 passed, 2 skipped, 19 subtests). Ruff passed for the alert service and regression tests. Live PostgreSQL/runtime, production calibration, notification delivery, and physical disconnect/reconnect checks remain pending. See [Phase 9 hybrid record](../phase-9/Hybrid-Alerts-Record.md). Proceed to Phase 10 next.

## Phase 10 outcome

Integrated the Phase 7 cause/context response and Phase 8 MQ-135 trend into the existing authenticated workspace. Modeled outdoor context has an explicit provider, scope, quality, and timestamp label and remains separate from indoor sensor cards, hygiene scoring, device history, and device exports. Cause evidence, inspection status, recovery trend, and incident source are displayed with provenance boundaries intact. Frontend and firmware-contract tests passed (48); TypeScript and Vite production build passed. Authenticated runtime checks and external context provider/database verification remain pending. See [Phase 10 hybrid record](../phase-10/Hybrid-Frontend-Integration-Record.md). Proceed to Phase 11 next.

## Phase 11 outcome

The USB gateway now retries serial open/read failures with interruptible capped backoff while leaving the HTTP sender alive. The sender retains ordered outbox data across transient API errors and acknowledges only a matching successful receipt. Added regression tests for reconnect, API retry and unacknowledged outbox recovery after process restart. Gateway suite passed (24 tests), and Ruff undefined-name checks passed. Full Ruff still reports five existing style/type-hint findings in unchanged code. Live API outage, physical USB disconnect/reconnect and retained-outbox restart checks remain pending, so Phase 11 is not accepted. See [Phase 11 hybrid recovery record](../phase-11/Hybrid-Recovery-Record.md). Proceed to Phase 12 next.

## Phase 12 final-gate outcome

Local final software checks passed: backend 151 passed with 2 PostgreSQL/Redis integration skips and 19 subtests; frontend plus firmware contracts 48 passed; gateway 24 passed; production frontend build passed. The firmware contract suite alone passed 13 tests. Local ESP32 compilation was attempted with Arduino CLI 1.5.1 and core 3.3.12, but `xtensa-esp32-elf-g++.exe` failed to start with **Illegal System DLL Relocation**. No system DLL, registry, or security changes were made. Disposable database/service checks, live API/provider verification, physical serial and sensor acceptance, and research protocol approval/data remain pending. Phase 12 is not accepted. See [Phase 12 implementation record](../phase-12/Implementation-Record.md).

CI run #54 compiled firmware and passed gateway tests, but exposed a PostgreSQL migration version identifier longer than 32 characters and critical/moderate npm audit findings. The migration revision was shortened to `0008_facility_env`; the frontend lockfile now resolves Vite 6.4.6 and semver 6.3.2. CI run [#55](https://github.com/ManishGowdaT/IoTSense/actions/runs/51074664950) then passed all four jobs, verifying migrations/parity/rollback, npm audit, dependency checks, and ESP32 compilation. Phase 12 software checks are complete. Phase 12 remains pending physical acceptance, live API/provider checks, and approved evaluation evidence.
