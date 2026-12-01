# Current implementation crosswalk to the 30 November roadmap

This is a code/evidence inventory, not a declaration that any later phase passes its acceptance gate. Historical tests are labeled with their evidence date and scope.

| New phase | Status against its gate | Current evidence and remaining work |
|---:|---|---|
| 0 | **Software and database acceptance passed (1 December 2026).** | Permanent and fresh disposable PostgreSQL databases migrated through 0004 with Alembic parity; readiness and isolated authenticated API smoke passed. Backend suite, frontend/firmware contracts and live-mode production build results are recorded in `Phase-0-Acceptance-Record.md`. Route-contract drift is documented for the owning phases. |
| 1 | Partial; physical acceptance not passed. | ESP32 USB firmware compiles and diagnostics exist; 33 physical environmental frames were captured, replayed and displayed in earlier records. Heated BME gas remains unavailable; reference instrument, divider meter, warm-up/drift and disconnect/reconnect checks remain. |
| 2 | **Software gate complete (1 December 2026).** | Fresh disposable PostgreSQL migration through 0004 and Alembic parity are recorded in `Phase-0-Acceptance-Record.md`. Focused regression coverage verifies tenant-scoped device/user listings, cross-tenant denial, admin-only provisioning, one-time secret return with hash-only persistence, key rotation/revocation, and role rejection (`backend/tests/test_identity_provisioning.py`; 6 passed). Calibration and inspection/research schemas remain assigned to their roadmap phases, not Phase 2. |
| 3 | **Implementation present; acceptance pending.** | ESP32 now has an optional direct TLS-verified HTTPS path, SNTP timestamps, API sequence seeding, a persistent bounded flash outbox, ordered retry and explicit queue-full diagnostics. Contract tests pass. Firmware compilation is blocked here because the Arduino ESP32 platform is absent and package-index DNS is unavailable; no physical network/API delivery, reboot or outage test has been performed. See `docs/phase-3/Implementation-Record.md`. The existing USB gateway remains available. |
| 4 | **Software workflow implemented; phase acceptance pending field evidence.** | A development-only, deterministic MQ-135 characterization command now validates live labeled observations, fits independent session medians, hashes dataset provenance and emits a `pending_review` candidate. The apply tool enforces facility/sensor binding. No real labeled dataset, verified field response direction, reviewed baseline or approval is present. See `docs/phase-4/Implementation-Record.md`. |
| 5 | **Scoring software implemented; acceptance/activation pending Phase 4 field calibration.** | Added an isolated `paper-fusion-v1` backend engine with four required fresh-valid channel medians, fixed 0.40/0.30/0.20/0.10 weights, approved calibration anchors, source isolation, channel contributions, deterministic versioning and persistence. `hygiene-v1` remains default; no real Phase 4 calibration or score bands were applied. See `docs/phase-5/Implementation-Record.md`. |
| 6 | **Software implementation present; acceptance pending.** | Added persistent 120-second deterioration/recovery state, unavailable transitions, per-washroom locking, incident deduplication and a stale-state worker. Focused SQLite tests pass; PostgreSQL migration/concurrency and approved live calibration gates remain. See `docs/phase-6/Implementation-Record.md`. |
| 7 | Partial. | Cookie auth and a persisted workspace exist, alongside the established USB/demo UI. Not every live screen is API-backed; polling/backoff and all required browser role states need the roadmap gate. |
| 8 | Partial. | Authorized task lifecycle and event history are implemented/tested. Independent cleaning confirmation, recovery-window metrics and ERI are not evidenced. |
| 9 | Partial. | Persisted history, operational analytics and CSV exist. Blinded independent inspection workflow, immutable site/day split and research manifest remain. |
| 10 | Partial. | Explicit demo/sample separation, serial stale/reboot handling and gateway outbox exist. The complete deterministic scenario/replay matrix and repeated service/device fault recovery measurements remain. |
| 11 | Partial. | CI, local checks, dependency audits and isolated backup/restore rehearsal exist. Target TLS deployment, complete security/accessibility acceptance, operational monitoring and end-to-end physical acceptance remain. |
| 12 | Not started / research evidence pending. | No approved field protocol execution, independent labels, held-out M1–M4 comparison or reproducible measured-results package is present. Do not invent or infer those results. |

## Phase 0 baseline facts

- Git reference: `6a50c1b0b130593b458cef370c07f4c782a11f1b` (recorded before this Phase 0 update). The repository already had extensive modified and untracked work; no tag was created and no files were reset.
- Runtime at capture: Node v24.11.0, npm 11.6.1, Python 3.12.0, backend FastAPI 0.115.6, frontend Vite 6.4.5. See `baseline-inventory.json` for package scripts and the exact distinction between current and historical evidence.
- Frontend baseline: 27/27 frontend and firmware source-contract tests passed; TypeScript and Vite production build passed on 30 November 2026.
- Database: PostgreSQL was not running during this Phase 0 turn. Alembic generated the complete PostgreSQL upgrade SQL offline for migrations 0001–0004. A real isolated PostgreSQL HTTP ingestion and backup/restore rehearsal passed on 8 November 2026; its saved result is referenced above. Do not describe that as a fresh Phase 0 database startup.
- Secrets: the integration credentials file is ignored by Git. Never copy it into frontend environment or source control.
- Hardware: current wiring in the user-approved firmware record is BME680 0x76/SDA21/SCL22, MQ-135 GPIO34, MQ-3 GPIO35 through voltage dividers. Earlier paper examples reverse the MQ pins and mention MQ-137 as an alternative; those examples do not override the connected board. Current firmware sample period is 2 seconds; roadmap target for network telemetry is 10 seconds and requires an explicit later contract update.

## Open Phase 0 decisions/gaps

1. Resolve OpenAPI path/method gaps and parameter naming while implementing each affected route, maintaining compatibility for any client already in use.
2. Confirm the eventual network telemetry cadence (paper roadmap 10 seconds versus current USB firmware 2 seconds) before Phase 1/3 firmware contract changes.
3. Confirm retained historical data/DB migration and local startup evidence when Docker/PostgreSQL can run. Existing historical integration and offline generated SQL are recorded without claiming current service availability.
4. Agree that M2 remains a research/demo comparator and the Phase 5 paper algorithm—not fixed legacy score bands—is the only candidate future live algorithm, gated by approved Phase 4 characterization.

