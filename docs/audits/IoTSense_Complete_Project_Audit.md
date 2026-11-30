# IoTSense — Complete Project Audit & Implementation Readiness Assessment

Audit date: 1 November 2026 (Asia/Kolkata). Scope: repository source inspection and non-mutating checks. This report is the only file created by this audit. Existing working-tree changes were preserved. “Implemented” below means source exists; it does not imply successful hardware or database execution.

## 1. Executive Summary

IoTSense is currently a **USB browser demonstration with a separate backend foundation**, not an integrated production IoT platform. The React dashboard receives serial records directly, retains up to 900 samples in memory and computes a prototype score. Missing BME680 readings automatically become fixed sample inputs. The Python API implements authentication, device provisioning and telemetry persistence, but no active browser-to-ingestion bridge or database-backed dashboard connects these pieces.

**Readiness:** suitable for a clearly disclosed demonstration after hardware acceptance checks; not ready for claims of calibrated hygiene assessment, durable end-to-end monitoring, or operational cleaning verification. BME680 forced-mode/raw diagnostic findings supplied by the user are useful evidence but were not independently reproduced. No evidence supports declaring the sensor defective.

Highest priorities: preserve provenance; validate the BME680 configuration and heater; make telemetry reboot-safe; connect existing ingestion and read APIs; select one authoritative score policy; persist alerts and cleaning transitions; add repeatable tests.

## 2. Project Objective and Existing Architecture

Target: physical observations → trusted ingestion → durable readings → explainable indicators → facility dashboard and recorded operations.

Actual active path:

`ESP32 ADC/I²C → USB serial text + JSON → frontend/src/features/live/serial.ts → App.tsx React state → hygiene.ts → cards/charts/local incidents/CSV`.

Separate implemented backend path:

`HTTP client with X-Device-Key → api/telemetry.py → SQLAlchemy transaction → telemetry_events + sensor_readings + device last_seen`.

There is no call from the serial delivery callback to this backend. The firmware has no Wi-Fi/HTTP transport. Backend ingestion does not call `services/rules_v1.py` or write score/incident rows. The intended complete chain therefore breaks at communication-to-backend, backend-to-scoring and database-to-dashboard.

## 3. Technology Stack

- Frontend: React 19, TypeScript strict mode, React Router 7, Vite 6, lucide-react, CSS tokens and responsive styles. See `frontend/package.json`, `frontend/tsconfig.json`, `frontend/src/theme.css`, `frontend/src/styles.css`.
- Hardware: Arduino ESP32 APIs, Wire, Adafruit Sensor/BME680, ADC1 GPIO34/35, 115200-baud serial.
- Backend: Python >=3.11, FastAPI, Pydantic settings/models, SQLAlchemy 2 synchronous sessions, psycopg, Alembic, Uvicorn, pwdlib/Argon2, SMTP.
- Persistence: PostgreSQL 16 Compose service; relational UUID keys, timestamp columns, JSON metadata and Numeric readings.
- Patterns: router/dependency-based API authorization; typed request boundary; React in-memory feature state; independent pure rule engine. No active event bus, job worker, WebSocket/SSE transport or telemetry outbox was found.

## 4. Repository Structure

| Area | Contents and responsibility |
|---|---|
| `frontend/src/App.tsx` | Most screens, fixtures, navigation, local incident/history state and exports |
| `frontend/src/features/live/` | Serial validation, fallback, browser scoring, alternate workspace and weather hook |
| `frontend/src/shared/` | Typed domain contracts, HTTP/config foundation |
| `backend/app/api/` | Auth/users, device registry, telemetry, liveness/readiness |
| `backend/app/models/entities.py` | 18 entity classes including operational/persistence models |
| `backend/app/services/rules_v1.py` | Standalone conservative indicator evaluator |
| `backend/migrations/versions/` | Initial schema and auth-session/reset-token migration |
| `backend/scripts/` | Organization and super-admin bootstrap commands |
| `firmware/esp32/IoTSenseLive.ino` | Current hardware sketch |
| `docs/` | Phase documentation, contracts and USB implementation plan |
| `tools/`, `output/pdf/` | Prior UI plan generator/artifact |

No project test source directory or CI workflow was identified in the repository file inventory. Generated dependencies, virtual environments and build artifacts were excluded from application-source review. Local secret-bearing `.env` values were not printed or included.

## 5. Implemented Features

| Feature | Evidence | Verified scope / remaining dependency |
|---|---|---|
| Navigation and dashboard UI | `frontend/src/app/routes.ts`, `App.tsx:21` | Screen routes/components exist; many records are fixtures |
| Serial connection and diagnostics | `serial.ts:183`, `App.tsx:242` | Port request/open/read/close, bounded log, EOF/error handling; physical execution unverified |
| Input validation | `serial.ts:38` | Integer ADC bounds, pin bounds, finite BME values; invalid BME does not discard valid MQ |
| Freshness and session history | `App.tsx:152,175` | 900 records, 10-second freshness; volatile only |
| User sessions / CSRF / role checks | `backend/app/api/auth.py:196,218,234` | Server-side implementation exists; browser login is disconnected |
| Device registry | `backend/app/api/devices.py:110,133,168,180,201` | Scoped listing/provision/revoke/rotate; requires database and authenticated user |
| Telemetry storage | `backend/app/api/telemetry.py:153–215` | Key authentication, time window, hash/idempotency, transaction; not exercised against DB |
| Health probes | `backend/app/api/health.py:13,24` | Liveness distinct from SELECT 1 readiness |
| Schema and migration chain | `entities.py`, revisions 0001/0002 | Tables and indexes exist; applied state unknown |

## 6. Partially Implemented Features

| Feature | Status and gap | Priority / dependency |
|---|---|---|
| BME680 readings | Library configuration exists; finite values alone do not establish valid conversion or heater stability | High; hardware validation |
| Hygiene score | Browser demo formula and backend calibrated-index evaluator disagree | High; approved policy/provenance |
| Alerts | Local Dirty threshold events; backend incident tables unused by ingestion | High; score persistence |
| History/analytics/CSV | Browser session graphs/export exist; reload loses observations | High; read API + ingestion bridge |
| Auth/user administration | API exists; UI remains illustrative | High; session client integration |
| Provisioning | API exists; UI button reports unavailable service | High; authenticated registry integration |
| Error recovery | Serial exceptions handled; BME begin failure never retried | Medium; sensor state machine |
| Configuration/deployment | Examples, Compose DB, API config available; full service deployment/backup policy absent | Medium; integration acceptance |

## 7. Missing Features

No implemented runtime routes were found for database-backed dashboard summaries, facility/washroom management, historical reading queries, score queries, incident transitions, cleaning task/event operations, notification delivery/preferences, or audit-log viewing. Models/contracts are not working APIs. No durable browser telemetry queue, reconnect replay, fleet stale-status worker, retention job, production release pipeline, backup restoration proof, or hardware-in-loop test was found.

## 8. Frontend Audit

**High — disconnected identity:** `App.tsx:95` hardcodes Facility Admin. `App.tsx:517` sign-in only shows a notification and offers preview navigation. This is a demo UI, not access enforcement; protected backend APIs still have server authorization. Integrate `/auth/me`, login/logout/refresh/reset and error states before exposing administration.

**High — fixture-driven features:** `App.tsx:43–66` defines washrooms/tasks/alerts; operational screens use these fixtures and temporary state. `features/dashboard/api.ts:5` requests `/dashboard`, but it has no UI caller and no matching runtime backend route. The generic HTTP boundary includes credentials but does not automatically attach CSRF headers (`shared/api/http.ts:17`).

**High — source mixing:** `serial.ts:154–158,218` inserts 30°C, 68% RH, 1014 hPa and 55 kΩ when physical BME is invalid. The score accepts `bme680_simulated` (`hygiene.ts:63`). This is demo functionality, never independent evidence of cleanliness. Many current cards/history labels identify samples, but source-aware export and every downstream incident must remain explicit.

**Medium — duplicate abandoned UI:** `App.tsx:107,223` has `liveOnly=false`; `LiveWorkspace.tsx` is inactive. External weather panel is gated by `false` at `App.tsx:241`. Thus an implemented weather hook is not an active BME source. Consolidate only after integration, without redesigning the established UI.

**Medium — maintainability/performance:** most UI/business wiring resides in one large file. Analytics repeatedly filters history per sample and evaluates rules (`App.tsx:414–425`), giving quadratic work across the session; 900-record cap limits impact. Extract feature modules and precompute adjacent-sample results incrementally.

UI has responsive CSS, keyboard row handling, aria labels and stale displays; no fresh browser/accessibility/mobile visual verification was performed. Placeholder metrics on system-health screens do not query the implemented probes.

## 9. Backend and API Audit

`backend/app/main.py:32–37` registers only health/auth/users/devices/telemetry routers. Runtime FastAPI routes are the authority; `backend/openapi.yaml` also describes planned capabilities and must be reconciled before SDK generation.

Positive implementation: bounded Pydantic DTOs, JSON metadata validation, normalized email, hashed random session/device/reset credentials, credential revocation, CSRF checks, tenant-scoped device queries, audit records for account/device mutations and structured problem responses.

**High — no rule pipeline:** `_accept_telemetry` commits readings without calling `evaluate`; no source import/caller wires the rule engine into the application. Add an atomic evaluator/persistence boundary or reliable transactional job after calibration policy approval.

**High — protocol mismatch:** firmware device identity is a string and records use uptime, hPa/kΩ and flat MQ fields; backend expects UUID identity, timezone-aware observation time, firmware version and metric/unit observation arrays (`telemetry.py:48,94`). An explicit adapter and registry mapping are required.

**Medium — ingestion metadata gaps:** unknown sensor keys are accepted with null `sensor_id`; empty observations are permitted, and an empty event marks a device online (`telemetry.py:100,179–200`). Define expected capabilities and heartbeat semantics. Quality defaults to valid, while uncalibrated MQ should be marked uncalibrated at the trusted adapter.

## 10. Database Audit

Hierarchy: organization → facility → washroom → device → sensors; device → telemetry events → readings; washroom → hygiene scores → score inputs; incidents → alert events/tasks → cleaning events; users → sessions/reset tokens; audit logs and notification preferences provide foundations.

Foreign keys use RESTRICT and useful time/device indexes exist. Telemetry has unique `(device_id, sequence)` (`entities.py:168–189`), sensors unique `(device_id,sensor_key)`, users unique normalized email. Two linear Alembic revisions exist. No schema application, migration parity, CRUD or restore was verified.

**High — reboot sequencing:** firmware resets `sequenceNumber` to zero (`IoTSenseLive.ino:32,140`); backend requires globally increasing per-device sequences and uniqueness (`telemetry.py:165–178`). A direct adapter using these numbers will reject records after reboot. Add boot/session ID with revised uniqueness or durable adapter sequencing before connecting ingestion.

**Medium — integrity:** score ranges, status/role/quality domains have no CheckConstraint in the inspected model/migration. Cross-organization task assignee relationships are not enforced by the bare foreign keys. Add domain/tenant checks when implementing operations. Incident deduplication key is not unique (`entities.py:255`); concurrency-safe alert creation needs a constraint/locking strategy.

No operational rows can be inferred from table definitions. Production retention, aggregation and partitioning should follow measured load, not precede basic integration.

## 11. ESP32 and Sensor Integration Audit

Correct current wiring constants: BME680 0x76, SDA21/SCL22, MQ135 GPIO34 and MQ3 GPIO35 (`IoTSenseLive.ino:12–23`). Both divider calculations assume 10k/18k; verify actual resistors before trusting reconstructed sensor voltage. ADC uses 12-bit/11dB; voltage is a nominal raw/4095×3.3 calculation, not independently calibrated millivolts (`:40–52,191–194`).

BME configuration uses 8x temperature, 2x humidity, 4x pressure oversampling, filter size 3 and 320°C/150ms heater. `performReading` delegates forced-mode/timing to the Adafruit library; no direct-register diagnostic or Bosch status verification is implemented. Library version is not pinned in a firmware manifest. Initialization failure continues MQ operation; `bmeDetected=false` is never retried. Reading failures continue MQ sampling (`:79–85`).

**High — invalid gas accepted:** finite checks allow zero gas resistance (`:80–89`); browser allows zero (`serial.ts:59–64`). A successful library call and finite zero are not proof of valid/stable heater gas measurement. Add gas-valid/heat-stable/new-data evidence, range/quality flags and conversion timeout/status diagnostics appropriate to the actual installed library.

User-reported constant compensated readings and changing forced-mode raw readings suggest configuration/compensation/status investigation. Inspect chip identity/calibration coefficients, actual register writes, measurement index/timing and heater readiness alongside known-good examples. These findings do not prove hardware failure. The repository does not contain enough captured diagnostic evidence to identify a unique physical root cause.

MQ indices are raw ADC percentages. They are neither accurate NH3/alcohol concentration nor scientifically validated hygiene measurements. Document warm-up, baseline drift, environment and calibration; retain raw measurements unchanged. Temperature offset is zero as requested. Firmware emits human text plus newline JSON; a canonical JSON-only telemetry channel would reduce ambiguity while preserving optional diagnostic text.

## 12. Real-Time Data Flow Audit

| Stage | Current result |
|---|---|
| Physical acquisition | Code implemented; latest physical behavior unverified |
| USB reception | Browser Web Serial implemented; Chromium secure context/user selection required |
| Record validation | JSON plus compatibility text parsing; client receive time added |
| Sample pairing | Text parser accumulates both MQs, flushes on separators/350ms idle; can mix values across malformed cycles because no explicit boot/frame boundaries |
| Duplication | JSON sequence check exists; text delayed 200ms so JSON can replace it; delayed JSON beyond that can still duplicate a sample |
| Clock semantics | Firmware uptime + browser receive time; no synchronized physical observation timestamp |
| Backend transmission | Absent from active path |
| Durable readings | Only if an independent authenticated HTTP client calls ingestion |
| Stored score/alerts | Not wired |
| Dashboard updates | Local state updates; no DB feed |
| Operations | Sample/local actions, no durable transitions |

**High — boot-only log:** the supplied screenshot shows ROM boot/startup text, not MQ records. That proves serial bytes arrive; it does not identify whether firmware is blocked, repeatedly resetting, running a different sketch or simply shown before later records. Website fallback cannot generate physical MQ measurements. Obtain a timed complete log and confirm uploaded firmware before claiming resolution.

## 13. Security and Reliability Findings

| ID | Priority | Evidence and assessment | Improvement |
|---|---|---|---|
| S1 | High | `auth.py:171` limiter is process-local and keyed by IP+email; multiple workers/restarts and distributed guessing weaken protection | shared limiter, IP/account/global budgets, proxy policy |
| S2 | Medium | `telemetry.py:216–223` checks body size inside endpoint after DTO parsing; `request.body()` also buffers payload | enforce limit before parsing at middleware/proxy |
| S3 | High potential | latest-sequence query and insert lack per-device locking; concurrent different sequences may both pass | transaction/locking and concurrency tests |
| S4 | Medium | sync DB work inside async telemetry endpoint may block event loop | sync route/thread boundary or measured async conversion |
| S5 | High if deployed as-is | development Compose publishes PostgreSQL to host with example credentials | local binding, managed secrets, network isolation, backup policy |
| S6 | Medium | development config, broad backend dependency ranges, no firmware dependency lock | reproducible release pins and advisory checks |
| S7 | Medium | hardware starts without application-level boot/session identity and retry queue | boot-aware schema and bounded replay/outbox |
| S8 | Low | readiness only checks SELECT 1 | migration/schema readiness checks before traffic |

No current CVE claim is made. Registry advisory scans were not executed; version ranges alone cannot establish vulnerability. No local secrets were disclosed. TLS, reverse proxy headers, production cookie/CORS deployment, SMTP delivery and remote access controls remain unverified. Secure cookies default true, requiring deliberate local-vs-production setup.

## 14. Testing and Build Results

Checks executed during this audit:

| Check | Result | Detail |
|---|---|---|
| `frontend/node_modules/.bin/tsc.cmd --noEmit --incremental false -p frontend/tsconfig.json` | PASS | Exit 0; no output/generated files |
| Python AST parsing | PASS | 24 app/script/migration Python files parsed in memory; no bytecode |
| `backend/.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q backend/tests` | BLOCKED | No module named pytest; no repository tests directory identified |
| `backend/.venv/Scripts/python.exe -B -m ruff check --no-cache ...` | BLOCKED | No module named ruff |
| Frontend automated tests/lint | UNAVAILABLE | No scripts/test suite identified |
| Fresh Vite production build | NOT RUN | Writes dist/build metadata, prohibited by audit-only file constraint; previous chat build success is not a fresh audit result |
| DB/migrations/integration | NOT RUN | Would require service availability/setup and potentially writes; no migrations applied |
| Firmware compile/upload/hardware | NOT RUN | No board interaction or dependency installation authorized by this audit |
| Dependency advisory scan | NOT RUN | Network/advisory check not performed; no vulnerability verdict |
| UI visual/accessibility/load | NOT RUN | No browser session or load exercise in this audit |

No dependencies installed, configuration changed, services deployed or application source modified. Git status showed pre-existing modifications and untracked live-feature files; these were preserved.

## 15. Critical Bugs and Technical Debt

No independently reproduced Critical security exploit was established. Highest verified blockers are High priority: disconnected persistence path; incompatible telemetry/identity/sequence contracts; disconnected auth/UI; two inconsistent score policies; unresolved sensor validity; volatile operations/history. Medium debt includes text framing/duplication risk, monolithic screen code, stale documentation, disabled alternate weather/workspace paths and incomplete database domain checks.

Backend rule engine requires calibrated MQ135 relative index and approved bands (`rules_v1.py:101–198`); browser uses fixed ADC normalization and 50% MQ135/50% BME gas, plus optional cleaning bonus (`hygiene.ts:4–14,63–78`). Scores will not agree by design. Select/version a demo policy and a separately approved measured policy, with explicit provenance on every score and incident.

## 16. Recommended Architecture Improvements

Reuse current React/FastAPI/PostgreSQL/firmware; no rewrite is justified. Define a single observation envelope with device registry UUID, boot ID, sequence, firmware version, observed/received time, unit, raw value, quality and source. For initial USB delivery use a deliberate adapter to existing ingestion, with bounded queue and retry/idempotency rules. Do not embed long-lived production device credentials casually in distributed frontend bundles.

Expose tenant-scoped reading/summary/score endpoints; start with polling. Evaluate once per accepted event, persist score inputs and rule version, and create incidents transactionally. Link human task transitions to authenticated actors. Add SSE/WebSockets only after the simpler durable pipeline meets latency requirements. Keep external weather as optional context, never a substitute for indoor gas measurement.

## 17. Prioritized Development Roadmap

| Phase | Objective / existing reuse | Fixes and affected modules | Dependencies | Acceptance criteria / tests |
|---|---|---|---|---|
| 0 — Provenance baseline | Stabilize existing demo | `serial.ts`, `hygiene.ts`, `App.tsx`; document sample policy, remove misleading physical claims | none | Exact ADC values unchanged; sample source visible in cards/history/CSV/alerts; reconnect/stale/missing cases covered |
| 1 — Hardware validation | Reuse sketch and library settings | firmware; conversion status, heater validation, retry, warm-up, calibration log | physical board, installed library version | Timed changing readings with valid flags; failed BME never blocks MQ; no gas validity from zero; compare forced-mode trace |
| 2 — Unified telemetry | Reuse ingestion validation/key registry | schema adapter, boot identity, units, clock/queue/idempotency | phases 0–1; registered test device | reboot, duplicate, out-of-order, offline replay and malformed payload integration tests pass; no cross-device pairing |
| 3 — Durable dashboard | Reuse ORM/migrations, HTTP helper/routes | read APIs, auth state/CSRF, registry UI, USB upload boundary | phase 2; migrated test DB | Reload/second authorized browser retrieves same history; tenant isolation and revoked credentials tested |
| 4 — Authoritative scoring | Reuse rules_v1 and score/input tables | approved calibration/bands; evaluation transaction; source-version persistence | phase 3; validated calibration | Recorded score reproducible from inputs; missing/stale/uncalibrated returns unknown; simulation cannot become measured evidence |
| 5 — Operations | Reuse incident/task/event models and existing screens | incident transitions, assignment/start/complete, actor/audit trail, dedup | phase 4 + auth | dirty event opens one incident, authorized worker completes task, events survive restart; illegal transitions rejected |
| 6 — Analytics/notifications | Reuse charts/CSV/preferences | DB time-window queries, pagination, retention, delivery worker | phase 5 | timestamp/unit/source-correct reports; duplicate notification/retry tests; bounded history query performance |
| 7 — Release hardening | Reuse config/health/docs | test suites/CI, dependency scans, deployment/TLS/secrets, restore and observability | prior acceptance | reproducible build/firmware, migration upgrade rehearsal, backup restore, role matrix, soak/disconnect/load and accessibility checks |

Each phase is an acceptance gate; no phase is considered complete from a page or model alone. Prioritize phases 0–3 for a reliable major-project demonstration before fleet features.

## 18. Major Project Demonstration Readiness

Ready in source: navigable visual prototype, USB ingestion adapter, raw ADC display, session graph/CSV, disclosed sample BME fallback, explainable demo score. Conditional: physical MQ stream must be demonstrated on the actual uploaded firmware. Not ready: validated BME gas measurement, calibrated hygiene claim, end-to-end stored live dashboard, persistent operations or production access workflow.

Demonstration gate: record board/firmware/library versions; display matching serial/dashboard ADC values; show unavailable-vs-sample provenance; unplug/reconnect without stale Clean status; export evidence; explicitly identify features still using fixtures. For a full-system demonstration additionally prove database rows and a persisted incident/task lifecycle after browser reload.

## 19. Immediate Next Steps

1. Preserve current UI and capture a complete 30–60 second serial log including boot, initialization and repeated measurements; compare the actual uploaded sketch with the repository.
2. Validate BME680 chip/configuration/conversion/heater status with the reported forced-mode diagnostic evidence. Keep physical gas quality unresolved until measured.
3. Approve one canonical schema, boot handling and provenance policy before connecting USB events to existing telemetry storage.
4. Add the missing read/auth integration and automated acceptance tests using an isolated test database, after implementation authorization.
5. Persist one washroom’s readings and score evidence, then implement one incident-to-cleaning workflow before expanding scope.

**Audit only: implementation is deferred pending the user's next instruction.**
