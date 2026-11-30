# IoTSense full integration plan

Prepared 7 November 2026. Continues the current Phase 0–7 roadmap using the implemented firmware, gateway, FastAPI APIs, models and React screens.

## Target workflow

ESP32 → newline USB JSON → Python gateway / durable SQLite outbox → authenticated FastAPI ingestion → PostgreSQL observations and score evidence → organization-scoped APIs → React dashboard → incidents → assigned cleaning tasks → reports and in-app notifications.

During integrated operation the gateway owns COM13 and the website reads the API. Browser USB remains an explicitly selected bench mode. Begin with North Wing · Washroom 1.

## Current baseline

- 26 frontend/firmware checks, 16 gateway tests and 37 backend tests pass. One Redis integration test is skipped locally. Frontend build and focused static checks pass.
- Gateway supports current 32-character boot IDs, independent environmental validity, exact MQ counts and separate calibrated/averaged ADC metadata.
- A saved 33-frame physical capture maps successfully through the browser parser and gateway.
- Physical browser display and environmental-only BME recovery were observed. Heated gas conversion remains unresolved. The 300 C / 100 ms trial compiled but upload was blocked by port ownership.
- PostgreSQL migration acceptance, durable physical ingestion, integrated browser operations and deployment recovery remain pending.

## Phase 0 — Reconcile contracts and startup

### Work

1. Preserve the existing working tree and record the starting configuration.
2. Align source, per-metric quality, boot ID, sequence, units and freshness across firmware, gateway, API and exports.
3. Verify independent BME environment/gas quality and original MQ counts through every boundary.
4. Document explicit sample, direct USB and persisted live modes. VITE_DATA_MODE is selected when starting/building the frontend.
5. Prepare a repeatable Windows preflight/startup path covering runtime availability, API readiness, database readiness and serial ownership.
6. Reconcile local and CI dependency versions and firmware build identity.

Files include frontend/src/features/live/serial.ts, frontend/src/shared/config/env.ts, frontend/.env.example, gateway/telemetry.py, gateway/run.py, backend/openapi.yaml, firmware/esp32/IoTSenseLive.ino, .github/workflows/ci.yml and setup guides. Add a small tools startup/preflight script only where needed.

Acceptance requires repeatable startup, preserved local configuration, consistent source/quality semantics and exact ADC preservation.

## Phase 1 — Freeze acquisition and capability evidence

### Work

1. Complete the pending heater trial when hardware is available.
2. Expose heater profile, heater-enabled state and recovery reason in telemetry and the UI.
3. Preserve environmental-only recovery during gas failure.
4. Record board, firmware hash, core/libraries, fixed address 0x76 and GPIO34/35 mapping.
5. Verify startup/reboot, retry, freshness and continuous MQ output.
6. Complete voltage and environmental accuracy checks against reference instruments.

Files include the firmware sketch/tests, gateway mapper, browser parser and docs/hardware/Phase-1-Validation-Record.md.

Acceptance requires at least 30 consecutive records, exact MQ mapping, new boot identity after reset and correct per-metric quality. Physical gas requires genuine gas-valid/heater-stable evidence. Missing gas can coexist with measured environmental values. Stable acquisition contracts allow software integration to proceed while physical checks are deferred.

## Phase 2 — Provision PostgreSQL and connect the gateway

### Work

1. Inspect local PostgreSQL availability and prepare an explicitly isolated development database. Record database identity and current Alembic revision before reviewed migrations.
2. Provision organization, facility, North Wing · Washroom 1, users, ESP32 and expected sensors using existing scripts/APIs. Fill missing setup capabilities with an idempotent local setup command.
3. Issue the device key through the existing authenticated API and store it in protected local configuration.
4. Configure gateway API origin, serial port, firmware version and outbox path.
5. Exercise sequence synchronization, duplicate receipts, reboot-safe sequence assignment and outbox replay.
6. Test API outage, full queue, revoked credentials, delayed retries and process restart.

Files include gateway/run.py, gateway/outbox.py, gateway/telemetry.py, gateway/tests/, backend/scripts/, backend/app/api/devices.py and backend/app/api/telemetry.py. Existing migrations are reviewed and applied to the isolated target.

Acceptance requires one captured or physical frame to persist with exact values/provenance, one event after replay, and durable delivery across restart/outage. Device keys remain gateway credentials.

## Phase 3 — Integrate identity and the established React screens

### Work

1. Start FastAPI against the isolated PostgreSQL database and verify health/readiness.
2. Enable VITE_DATA_MODE=live and check the /api proxy under the intended development and demo commands.
3. Connect session login/current-user/refresh/logout and CSRF using the existing HTTP client.
4. Reuse established layouts/navigation while replacing fixtures screen by screen. Use PersistedWorkspace as the existing API integration reference.
5. Connect dashboard, washrooms, sensor detail, device health and bounded history first.
6. Implement loading, empty, stale, degraded and recoverable errors. Bound polling and ignore/cancel obsolete requests on navigation/logout.
7. Preserve facility filters and selected room.

Files include frontend/src/App.tsx, frontend/src/features/live/PersistedWorkspace.tsx, frontend/src/shared/api/http.ts, frontend/src/features/dashboard/api.ts, frontend/vite.config.ts, backend/app/api/dashboard.py and backend/app/api/washrooms.py.

Acceptance requires identical persisted readings after reload and in a second authorized session, denied cross-organization access, correct expired-session behavior and API-driven rendering while the gateway owns USB.

## Phase 4 — Integrate one authoritative scoring policy

### Work

1. Reconcile the browser gas/VOC prototype formula and the backend hygiene-v1 policy before presenting a shared score.
2. Use persisted backend evaluations for integrated operational displays, incidents and reports. Keep browser estimates explicitly identified as demos.
3. Configure reviewed MQ-135 baseline/attention/alert anchors, calibration version, approval evidence and score bands through an administrative setup path.
4. Display algorithm version, quality, exact evidence links, exclusions and explanation in the current analysis/detail screens.
5. If the earlier 50 percent gas / 50 percent BME VOC formula is required operationally, implement it as a separately reviewed algorithm revision with calibration and tests.

Files include backend/app/services/rules_v1.py, backend/app/services/scoring.py, backend/app/core/config.py, backend/app/api/telemetry.py, frontend/src/features/live/hygiene.ts and the existing analysis/detail screens.

Acceptance requires deterministic persisted output and agreement across API, UI and CSV. Invalid, stale, simulated or unapproved evidence yields an explicit unknown/degraded result.

Decision at this gate requires confirmation of the existing approved MQ-135 backend policy or the gas/VOC revision. Thresholds and approval evidence must come from reviewed project experiments. Missing BME gas does not block an approved MQ-only backend policy, but prevents the full browser gas/VOC estimate.

## Phase 5 — Connect incidents and cleaning lifecycle

### Work

1. Connect existing incident list/acknowledge/resolve APIs to established alert screens.
2. Integrate task creation, staff assignment, start/completion/cancellation and role-aware controls.
3. Preserve incident/task relationships, valid transitions, CSRF and audit history.
4. Verify deduplication/cooldown under repeated and concurrent ingestion.
5. Show source, observation time and evidence explanation beside operational events.

Files include backend/app/api/operations.py, backend/app/api/telemetry.py, existing operations models/migrations and React alerts/cleaning screens.

Acceptance requires one qualifying event to create one incident, authorized assignment/completion and persistence across reload/restart. Unauthorized users and other organizations cannot mutate events. Task completion remains a recorded staff action.

## Phase 6 — Integrate analytics, exports and notifications

### Work

1. Replace fixture analytics with the existing stored-data reports and history queries.
2. Connect time range, facility, room, source, pagination and aggregation controls.
3. Export acquisition source, quality, units, UTC timestamps and score version. Preserve missing intervals.
4. Connect in-app notification list, unread/read state and preferences.
5. Document current quiet-hours behavior. In-app notices are immediate in the existing implementation.
6. Add email transport, retry/dedup and delivery acceptance only if email is required and configured.

Files include backend/app/api/analytics.py, backend/app/api/notifications.py, PersistedWorkspace and existing analytics/notification/preferences screens.

Acceptance requires report/CSV reconciliation against stored rows, reproducible filtering and persisted read state without duplicate notices.

## Phase 7 — Integrated acceptance and release

### Work

1. Run CI including disposable PostgreSQL migration round-trip, real Redis limiter integration, frontend build and pinned firmware compilation.
2. Add targeted end-to-end coverage through login, persisted readings, score evidence, incident, assigned task and CSV export.
3. Verify tenant isolation, CSRF, revoked device keys and concurrent telemetry transactions.
4. Rehearse isolated backup/restore and record recovery results using the release runbook.
5. Check keyboard navigation, focus, contrast and responsive layouts.
6. Review dependency advisories, secrets, HTTPS/proxy settings and shared Redis throttling for hosted production use.
7. Document runtime logs, operational alerts, retention, startup and recovery commands.
8. Prepare architecture/data-flow/wiring diagrams, experiment method, screenshots, verification evidence and limitations for the demonstration.

Files include .github/workflows/ci.yml, targeted frontend/backend/gateway tests, docs/deployment/Phase-7-Release-Runbook.md and docs/hardware/Phase-7-Progress.md.

Acceptance requires a repeatable demonstration through persisted readings, approved scoring, incident/task lifecycle and reconciled exports, plus durable retry/restart and correct access control.

## Execution order and dependencies

1. Phase 0 contract and startup reconciliation.
2. Phase 2 isolated database/provisioning/gateway using captured frames while physical Phase 1 work is deferred.
3. Phase 3 authenticated persisted dashboard, retaining the current UI.
4. Phase 4 reviewed scoring configuration and policy decision.
5. Phase 5 incident-to-cleaning workflow.
6. Phase 6 reporting and notification integration.
7. Phase 7 service/browser/security/recovery acceptance.
8. Close deferred Phase 1 physical gates and rerun the final physical demonstration.

Record changed files, commands, pass/fail/blocked results, database revision, firmware hash, input capture identity and remaining dependencies at each gate. Track automated software tests, running-service integration and physical/reference measurements separately. Preserve uncommitted user work and inspect explicitly isolated database targets before migrations.

## First implementation increment

Begin Phase 0 reconciliation and inspect local PostgreSQL availability. Prepare an idempotent isolated setup and exercise the gateway/API path using the saved 33-frame hardware capture. Establish persisted reading/session acceptance before expanding fixture replacement across screens. Hardware connection and heated gas recovery remain tracked under Phase 1.
