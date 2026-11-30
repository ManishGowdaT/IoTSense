# IoTSense — Project-Specific Phase-Wise Implementation Plan

**Major project:** Smart Washroom Hygiene Monitoring and Facility Operations Platform  
**Prepared:** 1 November 2026  
**Basis:** Repository audit at `docs/audits/IoTSense_Complete_Project_Audit.md` and the supplied Phase 0–7 reference plan.

## Purpose and delivery rule

Complete and connect the code already present in IoTSense. The project uses React/TypeScript/Vite, a FastAPI/SQLAlchemy/Alembic backend, PostgreSQL and ESP32 firmware. It currently has a functional UI prototype and an independent backend foundation; it does not yet have a verified end-to-end hardware → persistent API → dashboard pipeline.

A phase is complete only when its acceptance gate passes. A screen, database model, firmware sketch or API route alone is not evidence that the feature works end to end. Keep the existing UI design, use North Wing · Washroom 1 as the initial demonstration space, and label physical, simulated, missing, invalid and stale values at every boundary. Never claim uncalibrated MQ responses prove a concentration, cleanliness or pathogen absence.

## Target demonstration architecture

```text
ESP32 + BME680 + MQ-135 + MQ-3
  → newline-delimited USB JSON
  → trusted local USB gateway / adapter
  → authenticated FastAPI telemetry endpoint
  → PostgreSQL event + observations
  → backend rule evaluation and persisted score / incident
  → authorized dashboard query and operations workflow
```

The current browser Web Serial path may remain an immediate local demonstration aid. For durable backend ingestion, use a local gateway that owns the device key and performs bounded retries; do not place long-lived device keys in a public browser bundle. Start dashboard refresh with HTTP polling. Add Wi-Fi, cloud hosting or streaming only if project requirements justify them.

## Repository starting point

| Area | Existing source | Actual baseline |
|---|---|---|
| UI and routes | `frontend/src/App.tsx`, `frontend/src/app/routes.ts`, CSS | Many screens exist; static fixtures and local state supply much of their content. |
| USB reading | `frontend/src/features/live/serial.ts` | Web Serial JSON/text parser and diagnostics exist; actual physical session remains device-dependent. |
| Browser score | `frontend/src/features/live/hygiene.ts` | Prototype fixed normalization and BME gas proxy. |
| Alternative workspace | `frontend/src/features/live/LiveWorkspace.tsx` | Present but inactive; main app uses established screens. |
| API client | `frontend/src/shared/api/http.ts`, `features/dashboard/api.ts` | Generic cookie client exists; dashboard API helper has no matching runtime route/caller. |
| API | `backend/app/api/auth.py`, `devices.py`, `telemetry.py`, `health.py` | Auth, device registration and ingestion routes exist; dashboard/reading/operations read/write APIs do not. |
| Rules | `backend/app/services/rules_v1.py` | Pure evaluator expects calibrated MQ-135 evidence and approved thresholds; not invoked by ingestion. |
| Persistence | `backend/app/models/entities.py`, `backend/migrations/versions/` | Relational model foundation and two migrations; live database state was not verified. |
| Firmware | `firmware/esp32/IoTSenseLive.ino` | 0x76 BME and GPIO34/35 MQ USB sketch; serial counters reset on board restart; BME gas validity unproven. |
| Tests | frontend/backend | No project test suite was found in audit inventory; installed environment lacked pytest and Ruff. |

## Phases at a glance

| Phase | Objective | Priority | Depends on |
|---|---|---:|---|
| 0 | Stabilize app and establish trustworthy data provenance | Critical | None |
| 1 | Validate physical sensor acquisition and firmware behavior | Critical | 0 |
| 2 | Define canonical telemetry and build a secure USB gateway | Critical | 0; hardware envelope from 1 |
| 3 | Connect auth, ingestion, PostgreSQL queries and dashboard | Critical | 2; isolated migrated DB |
| 4 | Select one explainable score authority and persist evaluations | High | 1, 3, calibration evidence |
| 5 | Implement persistent alerts and cleaning operations | High | 3, 4, auth/role policy |
| 6 | Deliver historical analytics, reports and notifications | Medium | 3, 5 |
| 7 | Security, reliability, release and final demonstration | High | 0–6 |

---

## Phase 0 — Stabilize current project and sensor-data integrity

**Objective:** Make the current USB demo predictable and honest without redesigning screens or routes.

**Reuse:** `App.tsx`, `serial.ts`, `hygiene.ts`, existing sensor cards, status/empty-state components and firmware JSON output.

**Work:**

1. Create one provenance/state classification for each sensor value: `measured`, `simulated`, `missing`, `invalid`, `stale`. Preserve current raw MQ ADC values exactly. Mark each BME value and any score that uses sample inputs as simulated; never call it physical BME data.
2. Refactor reading fields minimally if needed so BME simulated values are not represented by the same physical-valid flag. Put fixed demo inputs behind one named configuration and make source labels visible in sensor cards, details, score explanation, history, alerts and CSV exports.
3. Audit all dashboard statuses. On disconnect, timeout, malformed record, invalid physical sensor or simulated-only inputs, do not leave a washroom marked Clean/Good/Normal as if that result were current physical evidence. Distinguish unknown/degraded from a real measured classification.
4. Treat BME failure independently: deliver valid MQ-3/MQ-135 ADCs; surface BME failure and apply only explicitly enabled sample mode. Do not infer missing MQ values.
5. Tighten JSON line framing and serial adapter boundaries. Reject invalid frames without retaining partial values across independent records. Handle CR/LF, malformed JSON, UTF-8 chunk splitting, startup logs, reboot and delayed text/JSON duplicate cases. Prefer one canonical JSON event per measurement.
6. Reset the right in-memory history on reconnect/device boot; suppress duplicate records only within the same device boot. Apply freshness at each display/calculation/export point, not only in the top banner.
7. Separate the “demo estimated indicator” language/formula from a future validated hygiene score. A sample BME VOC proxy must not be described as measured VOC. Disable cleaning detection when its humidity input is simulated.
8. Add focused unit tests using the existing frontend toolchain for JSON/text framing, source classification, invalid/missing/stale state, boot/reconnect, deduplication and exact ADC preservation.

**Files:** `frontend/src/features/live/serial.ts`, `hygiene.ts`, `App.tsx`, possibly a small provenance module and test files; firmware only for a small framing/quality fix if required. No redesign or backend schema migration.

**Acceptance gate:** Type check/build and focused tests pass; MQ ADC test values are byte-for-byte/number-for-number preserved; sample BME values are visibly identified everywhere they appear; failed sensor data cannot silently create a measured Clean/Good status; records from different cycles/boots never combine; disconnect/stale/invalid scenarios show an explicit safe state. Physical serial behavior still requires testing on the user’s board.

## Phase 1 — Validate ESP32, BME680 and MQ sensor acquisition

**Objective:** Establish which physical values and quality flags the existing hardware can reliably provide.

**Reuse:** Existing pins and wiring, `IoTSenseLive.ino`, Adafruit/Bosch driver already installed by the user, reported direct-register forced-mode diagnostics.

**Work:**

- Record board package, exact BME library versions, firmware build and diagnostic firmware revision. Keep BME address fixed at `0x76`, SDA 21/SCL 22; MQ-135 GPIO34 and MQ-3 GPIO35.
- Compare the installed driver’s configuration/measurement sequence against the user’s changing forced-mode raw measurement. Inspect chip ID, calibration coefficients, configuration read-back, new-data/measurement-in-progress/index and heater status. Do not infer hardware failure from default-like compensated values alone.
- Validate temperature/pressure compensation and timing; test gas heater as a separate experiment. Treat gas resistance as missing/invalid until gas-valid and heater-stability conditions pass; zero ohms is never accepted.
- Implement a bounded BME reinitialization/retry state machine. A BME failure must not stop MQ reads. Emit quality per sensor and a boot/session ID, sequence and uptime.
- Use calibrated ESP32 ADC millivolt support where available; average repeated readings while retaining the raw count. Verify actual resistor values and divider ratio. Document warm-up, drift and sensor response direction. Do not emit fake ppm or validated NH3/cleaning-agent claims.
- Emit a single machine-readable JSON record per measurement; send human diagnostic logs on a separate channel/format so the gateway cannot pair mixed text blocks.

**Files:** `firmware/esp32/IoTSenseLive.ino`, new wiring/library/experiment notes under `docs/hardware/`.

**Gate:** Record a repeatable timed run; consecutive readings are fresh and plausible; failed/removed sensors have correct quality; MQ operation survives BME failures; gas is valid only when verified. Hardware/library behavior cannot be signed off through source compilation alone.

## Phase 2 — Canonical telemetry and USB gateway

**Objective:** Bridge validated USB telemetry to the existing authenticated ingestion contract.

**Reuse:** `backend/app/api/telemetry.py`, device registry/key provisioning in `devices.py`, browser serial experience as an optional direct demo, Python project structure.

**Work:**

1. Define versioned envelope and metric mapping: registered backend UUID, device boot ID, sequence, firmware version, uptime, gateway receipt time, optional trustworthy observation time, metric, value, unit, quality and source. Map BME hPa to backend Pa and kΩ to Ω exactly once. Label uncalibrated MQ as uncalibrated.
2. Resolve string firmware ID to a registered device UUID in the gateway. Do not trust a device ID supplied by unauthenticated telemetry over the credential.
3. Make idempotency reboot-safe. Existing API unique key `(device_id, sequence)` and latest sequence check conflict with firmware sequence reset. Add boot-aware uniqueness/idempotency and migration, or gateway-owned durable monotonic sequence, then test reboot/replay.
4. Build a local USB gateway process that reads newline JSON, validates size/schema, maps units and submits `POST /api/v1/telemetry` with `X-Device-Key`. Keep key in ignored local config/OS secret store; mask it from logs/UI.
5. Add bounded disk-backed queue, exponential backoff, timeout, replay and duplicate receipt handling for backend outages. Preserve device uptime and gateway receipt separately; do not invent clock-synchronized observation timestamps.
6. Enforce expected sensor capability and missing/invalid semantics. Unknown sensors should be rejected or explicitly quarantined, not silently saved with null sensor association.

**Files:** new `gateway/` (or `backend/gateway/`) modules and configuration example; additive migration; telemetry DTO/model tests; firmware envelope changes from Phase 1.

**Gate:** Integration tests prove authenticated event and observations persist in a disposable DB; duplicate/retry is idempotent; reboot sequence works; out-of-order, invalid and revoked credentials are rejected; simulated source never enters as physical `live_hardware` evidence.

## Phase 3 — Persistent APIs, identity and live dashboard

**Objective:** Let authorized users query the exact hardware readings stored in PostgreSQL.

**Reuse:** existing auth/session/CSRF APIs, device registry, models/migrations, `requestJson`, dashboard routes/components.

**Work:**

- Implement organization-scoped APIs for dashboard summary, facilities/washrooms needed for one demo, current device/capabilities/last seen, paginated time-bounded sensor history and latest readings. Validate pagination and date ranges; add needed indexes additively.
- Connect frontend login, `/auth/me`, logout, refresh and CSRF header handling; remove the hard-coded preview role as the access authority. Keep a clearly separate sample workspace if needed.
- Replace fixture sources page-by-page with API data while preserving existing visual design. Add load, empty, stale, offline and recoverable error states. Poll latest state at a bounded interval; fetch history only on requested time range.
- Display source, quality, units, device and server/gateway timestamps. Keep “North Wing · Washroom 1” as the first integration target.
- Validate PostgreSQL migrations in a separate development/test database; never run destructive migrations against an existing user database.

**Gate:** A physical test reading is ingested, queried and shown with matching values/source/time; reload and second authorized session preserve it; revoked credential and cross-organization read are rejected; sample workspace cannot contaminate live records.

## Phase 4 — One authoritative hygiene-risk engine

**Objective:** Use one explainable, versioned calculation and label its evidence honestly.

**Baseline conflict:** Browser `hygiene.ts` uses prototype ADC normalization, BME gas resistance and a cleaning bonus. Backend `rules_v1.py` expects calibrated MQ-135 relative index and approved bands, and ingestion does not call it. These are competing authorities.

**Work:**

- Make backend evaluation authoritative for stored/live operational scores. Keep a browser-only preview formula explicitly named demo estimate if needed, but do not present it as the backend validated result.
- Define observation quality gates and calibration metadata for baseline/attention/alert thresholds. Until calibration and approval, return `unknown`/experimental indicator rather than validated clean/dirty.
- Separate demo-mode sample BME data from measured evaluation; simulated data cannot create measured alert evidence. Missing, invalid, stale, warming-up or uncalibrated values have explicit behavior.
- Version algorithm/config; persist exact reading IDs, sources, qualities, thresholds, output, explanation and time. Provide deterministic replay.
- Establish controlled experiments and calibration methodology with safety/academic adviser as relevant. Scores are environmental risk indicators, not pathogen detection or cleanliness proof.

**Files:** `backend/app/services/rules_v1.py`, telemetry transaction/service, models/migration, score API and frontend score presentation; keep `hygiene.ts` clearly demo-only or retire it after migration.

**Gate:** Identical inputs reproduce identical persisted output; boundaries tested; invalid/missing/stale/simulated evidence cannot produce measured Clean/Normal; API, dashboard and exported report agree exactly.

## Phase 5 — Persistent incidents and cleaning lifecycle

**Objective:** Connect a calibrated/approved alert to an auditable staff workflow.

**Reuse:** Incident, AlertEvent, CleaningTask, CleaningEvent, AuditLog models; current operations pages; existing authorization roles (map to existing values rather than inventing a parallel role system).

**Work:** Implement transactional incident creation/dedup/cooldown from approved rule events; list/detail/acknowledge/resolve APIs; task assignment, accepted/start/complete transitions; authorized staff and supervisor scopes; notes and event audit; UI integration preserving current routes; idempotent alert processing.

**Gate:** One controlled qualifying event creates one incident; authorized supervisor assigns; authorized worker completes; illegal transitions and unauthorized tenant access fail; reload/restart preserves evidence. Completion is an operational record, never automatic proof of hygiene.

## Phase 6 — Analytics, CSV and notifications

**Objective:** Make reporting reproducible from stored data.

**Reuse:** Existing chart components, date filters/CSV actions, NotificationPreference model, SMTP config foundation.

**Work:** DB-backed time-window analytics for readings, quality/freshness, device availability, incidents, response and task times; pagination/aggregation and documented timezone behavior; export source/unit/quality/timestamps and explicit score version; in-app notifications first, email only after delivery setup; user preferences/quiet hours; worker retry and dedup.

**Gate:** Report reconciles with queryable rows, handles gaps without interpolation claims, correct timezone/source, and retries do not duplicate notifications. Measured and sample data remain distinguishable.

## Phase 7 — Security, reliability, deployment and major-project demonstration

**Objective:** Deliver a reproducible local demonstration and evidence package.

**Work:** Add CI for frontend types/build/tests, backend lint/unit/integration, migrations and gateway tests; hardware soak/disconnect/recovery checks; concurrency/replay/tenant/auth/CSRF tests; dependency advisory scan; production cookie/CORS/TLS/proxy policy; secret handling; rate limiting shared across workers; reverse-proxy payload size limits; telemetry transaction concurrency controls; backup/restore rehearsal; logs/metrics/retention; pinned reproducible frontend/backend/firmware dependency versions; accessibility/mobile checks; operator setup/runbook.

Prepare architecture, wiring, data flow, ER, experiment method, test evidence, known limitations and viva screenshots. Demonstration: boot physical ESP32; show exact MQ values and BME quality/source; show gateway receipt; verify persisted record; show dashboard after reload; trigger controlled test alert; assign/complete cleaning task; refresh and show persistence; export timestamped source-aware analytics.

**Gate:** Repeatable end-to-end demonstration with genuine measurements for every “measured” field, authenticated gateway/API, durable records and correct access control. Any sample/experimental feature remains marked and excluded from measured conclusions.

## Recommended implementation order and milestones

1. **Phase 0:** Stabilize data/source states before making more features appear connected.
2. **Phase 1:** Resolve sensor acquisition quality. Failed BME validation must remain visible; do not replace it with purportedly real data.
3. **Phase 2:** Gateway/schema/credentials/reboot-safe ingestion.
4. **Phase 3:** Persistent reads and actual login.
5. **Phase 4:** Approve and connect score policy.
6. **Phase 5:** One full incident-to-cleaning workflow.
7. **Phase 6:** Reports and notification reliability.
8. **Phase 7:** Security, validation and presentation readiness.

Effort estimates are intentionally not fixed: hardware diagnostics, test infrastructure and database state have not been validated enough to make reliable day estimates. At each phase boundary, record files changed, commands run, pass/fail/blocked results and unresolved hardware/API risks. Do not claim unexecuted checks passed, install tools or modify database/deployment state without explicit authorization, or rewrite all layers in one phase.

## Immediate next action

Start Phase 0 only: inspect/protect existing screen behavior; establish provenance states; prevent simulated BME and stale readings from being represented as physical/clean evidence; harden serial frame boundaries and restart/dedup behavior; add focused parser/freshness/source tests; run existing type/build/test commands where available. Leave firmware sensor algorithm, backend migrations, gateway and deployment work for their own authorized phases.
