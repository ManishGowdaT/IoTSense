# Phase 0 acceptance record — 30 November 2026

**Roadmap:** `docs/audits/IoTSense_Complete_Phase_Wise_Implementation_Plan.md` (the user-supplied 13-phase plan).  
**Decision:** Software baseline documented. Final Phase 0 acceptance remains pending a fresh local PostgreSQL migration/readiness/API smoke. Phase 1 firmware work is recorded separately and does not close that gate.

## Acceptance evidence

- **Reference:** repository HEAD `6a50c1b0b130593b458cef370c07f4c782a11f1b`, recorded before Phase 0 documentation changes. The worktree was already dirty with extensive modified and untracked work. No tag was created, no checkout/reset/stash was performed, and pre-existing changes were preserved.
- **Environment:** Node 24.11.0, npm 11.6.1, Python 3.12.0, FastAPI 0.115.6, Vite 6.4.5, PostgreSQL client/server tools 18.6, Arduino CLI 1.5.1. Firmware build provenance and ESP32 core/Adafruit library versions are retained in `../hardware/Phase-1-Validation-Record.md`.
- **Frontend baseline:** `npm test` passed 27 tests (frontend serial/hygiene tests and firmware source-contract tests). `npm run build` passed TypeScript and Vite production build.
- **Database migrations:** PostgreSQL server is stopped in this local environment. Current Alembic revisions 0001–0004 generated PostgreSQL upgrade SQL offline to `../../output/phase0-migrations.sql` (11,880 bytes). Historical executable evidence exists: isolated PostgreSQL migration, authenticated API ingestion, duplicate handling, exact MQ persistence, revoked-key rejection and backup/restore verification passed on 8 November 2026; details are in `../operations/Phase-2-Integration-Results.json`. This is explicitly historical evidence, not a database run on 30 November.
- **API smoke:** authenticated API and live-workspace operations have saved isolated HTTP evidence in `../operations/Phase-2-Integration-Results.json`, `../operations/Phase-8-Acceptance-Results.json` and `../operations/Phase-8-Worker-Results.json`. The Phase 0 route inventory was separately generated from the current FastAPI runtime OpenAPI schema without connecting to PostgreSQL.
- **Contract inventory:** 33 runtime OpenAPI paths compared with 39 paths in `backend/openapi.yaml`. Path parameter naming mismatches and documented-but-unimplemented routes are captured in `route-inventory.json`; they remain visible work rather than silently treated as implemented.
- **Traceability:** all 22 existing requirements map to phases 0–12 in `source-to-requirement-traceability.md`. Phase deliverables, dependencies, gates, project decisions and current implementation crosswalk are recorded in the project roadmap and `phase-status-crosswalk.md`.
- **Scoring:** M2 (browser legacy 50/50 MQ-135/BME680 gas proxy plus conditional MQ-3 bonus), server `hygiene-v1` (calibrated MQ-135 rule), and future paper-aligned Phase 5 fusion are distinguished. No score behavior or thresholds changed.
- **Secrets:** `backend/secrets/phase2-integration.json` is ignored by Git; `git ls-files` found no tracked files under `backend/secrets` or `secrets`.
- **Hardware record:** the project roadmap records the board as ESP32 with BME680 address 0x76/SDA21/SCL22, MQ-135 GPIO34 and MQ-3 GPIO35 through dividers, based on the user's hardware description. Actual physical connections and divider safety still require meter/board verification. The repository's paper example has a conflicting pin order and mentions MQ-137 as an option; neither is substituted for the recorded installed setup. USB acquisition is now scheduled every 10 seconds; see `../phase-1/Implementation-Record.md`.

## Outstanding gates carried forward

1. Start PostgreSQL and perform a fresh migration/readiness/API smoke in the user's local environment; the checked-in/historical isolated evidence and current offline SQL generation do not replace this.
2. Resolve each OpenAPI drift item alongside its API-owning implementation phase and add contract conformance checks.
3. Capture a current UI baseline screenshot when the local app is available; no new screenshot was created in this documentation-only phase.
4. Hardware electrical safety, heated BME680 gas acquisition, reference comparisons, calibration, network firmware, paper scoring, timed alert processing, independent cleaning confirmation/ERI and research evaluation stay in their mapped later phases.

Phase 0 does not assert hardware or research acceptance. It establishes the current software baseline and an auditable, source-mapped sequence for the remaining work.

## Acceptance rerun — 30 November 2026

- A fresh disposable PostgreSQL 18.6 cluster was initialized at `output/phase0-pg-acceptance-20261130`; the existing Compose volume and application database were not opened, reset, or deleted. Docker Desktop's Linux engine was unavailable.
- Starting the disposable server on `127.0.0.1:5432` was denied by the execution environment (`could not bind IPv4 address "127.0.0.1": Permission denied`), including after an approved elevated retry. The cluster did not start. Migrations 0001–0004, DB connectivity, API startup/readiness, and PostgreSQL-backed API smoke were therefore **not run**. The attempt log is `output/phase0-pg-acceptance-20261130.log`.
- PostgreSQL is not listening on the expected local port. `/api/v1/ready` cannot be accepted without a live database connection. Existing historical migration/API evidence remains historical and does not satisfy this rerun.
- The frontend/firmware contract suite passed 34/34 and the production build passed in this rerun; these checks do not close the PostgreSQL gate.
- Backend pytest was started but produced no completion result before it was interrupted after hanging; count/result is **inconclusive**, not a pass. Re-run it after checking the backend test environment independently.

**Decision:** Phase 0 final acceptance remains **pending**. In a normal local PowerShell session, start PostgreSQL (or Docker Desktop), create a new disposable database, apply Alembic revisions 0001–0004, then run the documented API smoke and verify `/api/v1/health` and `/api/v1/ready`. Do not point the migration command at a database containing data that must be retained.

