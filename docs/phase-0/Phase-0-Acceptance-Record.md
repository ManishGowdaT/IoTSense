# Phase 0 acceptance record — 30 November 2026

**Roadmap:** `docs/audits/IoTSense_Complete_Phase_Wise_Implementation_Plan.md` (the user-supplied 13-phase plan).  
**Decision (updated 1 December 2026): PASS.** The PostgreSQL migration/readiness/API smoke gate is now verified against both the configured permanent database and a clean disposable database. The earlier 30 November blocked attempt below is retained as history; current evidence follows.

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
- Backend pytest collected 44 tests. The CSV export test was isolated with an 8-second subprocess timeout. Its SQLite fixture setup and call to `export_analytics_csv()` completed and returned a `StreamingResponse`; the hang occurred in the test's `asyncio.run()` while Windows created the event loop self-pipe (`socketpair`/`accept`). The traceback is inside Python's Windows asyncio event-loop initialization, before the response iterator is consumed. The failure is outside the database fixture and application/streaming code, and is consistent with a loopback-socket restriction in this Codex environment; rerun outside Codex to confirm. No application change or test skip was made. Full backend pytest remains **inconclusive** here; rerun outside Codex with a bound.

**Decision:** Phase 0 final acceptance remains **pending**. In a normal local PowerShell session, start PostgreSQL (or Docker Desktop), create a new disposable database, apply Alembic revisions 0001–0004, then run the documented API smoke and verify `/api/v1/health` and `/api/v1/ready`. Do not point the migration command at a database containing data that must be retained.

## Manual Phase 0 acceptance commands (PowerShell)

Run these in a normal local PowerShell session from the repository root. They create a separate PostgreSQL data directory and database on port 55432; they do not use or reset the Compose volume or the configured `iotsense` database. Keep `$cluster` and the assigned `DATABASE_URL` for the whole session.

```powershell
$ErrorActionPreference = 'Stop'
$pgBin = 'C:\Program Files\PostgreSQL\18\bin'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$cluster = Join-Path (Get-Location) "output\phase0-manual-$stamp"
$pgLog = Join-Path (Get-Location) "output\phase0-manual-$stamp.log"
if (Test-Path $cluster) { throw "Refusing to reuse existing data directory: $cluster" }
New-Item -ItemType Directory -Force output | Out-Null
& "$pgBin\initdb.exe" -D $cluster -U iotsense -A trust -E UTF8
if ($LASTEXITCODE -ne 0) { throw 'initdb failed' }
& "$pgBin\pg_ctl.exe" -D $cluster -l $pgLog -o '-h 127.0.0.1 -p 55432' start
if ($LASTEXITCODE -ne 0) { throw 'pg_ctl start failed' }
& "$pgBin\createdb.exe" -h 127.0.0.1 -p 55432 -U iotsense iotsense_phase0_acceptance
if ($LASTEXITCODE -ne 0) { throw 'createdb failed' }
$env:DATABASE_URL = 'postgresql+psycopg://iotsense@127.0.0.1:55432/iotsense_phase0_acceptance'
```

Then apply/check migrations and start the API in that same terminal:

```powershell
Set-Location backend
& .\.venv\Scripts\python.exe -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw 'Alembic migration failed' }
& .\.venv\Scripts\python.exe -m alembic current
if ($LASTEXITCODE -ne 0) { throw 'Alembic current failed' }
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second PowerShell window, run the API smoke checks:

```powershell
$health = Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
$ready = Invoke-RestMethod http://127.0.0.1:8000/api/v1/ready
if ($health.status -ne 'ok' -or $ready.status -ne 'ok') { throw 'Health/readiness smoke failed' }
$health
$ready
```

Run backend tests from `backend` in a third window with a 120-second process bound. A timeout terminates the test process and is a failed/inconclusive run, not a pass:

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$out = Join-Path $env:TEMP "iotsense-pytest-$stamp.out.log"
$err = Join-Path $env:TEMP "iotsense-pytest-$stamp.err.log"
$p = Start-Process -FilePath '.\.venv\Scripts\python.exe' -ArgumentList @('-m','pytest','-q') -WorkingDirectory (Get-Location) -NoNewWindow -PassThru -RedirectStandardOutput $out -RedirectStandardError $err
if (-not $p.WaitForExit(120000)) { $p.Kill(); throw "Backend tests timed out; inspect $out and $err" }
Get-Content $out
Get-Content $err
if ($p.ExitCode -ne 0) { throw "Backend tests failed with exit code $($p.ExitCode)" }
```

After recording results, stop only this disposable PostgreSQL cluster from the first terminal:

```powershell
& "$pgBin\pg_ctl.exe" -D $cluster -m fast stop
```

## Follow-up acceptance — 1 December 2026

### Permanent PostgreSQL database

- `backend/.env` resolved to the configured local PostgreSQL target (`iotsense` on `127.0.0.1:5432`); no process-level `DATABASE_URL` override was present. Credentials were not printed.
- Connection/authentication succeeded as database role `iotsense` against PostgreSQL 18.6. The role had database CONNECT and schema USAGE/CREATE privileges.
- Before migration, the only non-system schema was `public`; it contained no user tables or relations and no `alembic_version` row. The database therefore had no existing application data requiring backup. No database was reset or deleted.
- Alembic applied revisions `0001_initial_schema` through `0004_in_app_notifications`. `alembic current` reported `0004_in_app_notifications (head)`. The database has all 20 model tables; `alembic check` reports no new operations. Required unique constraints and indexes were inspected.
- A model metadata naming mismatch for the two token-hash unique constraints was corrected in `backend/app/models/entities.py` to match the names already created by migration 0002. No schema migration or data rewrite was needed; the follow-up Alembic check passed.

### Clean database and API smoke

- The previously initialized cluster at `output/phase0-pg-acceptance-20261130` was started on isolated port 55432. A fresh `iotsense_phase0_acceptance` database migrated through revision 0004 and passed `alembic check` with no drift. It was stopped after verification; its disposable test data remains isolated in that cluster.
- With the permanent DB configured, FastAPI started and `GET /api/v1/health` and `GET /api/v1/ready` returned 200/`ok`; `/api/v1/openapi.json` returned 200 and unauthenticated `/api/v1/auth/me` returned the expected 401.
- Against the disposable PostgreSQL DB, an isolated test account/workspace verified API readiness, login (200), authenticated `/auth/me`, organization-scoped washroom listing, CSRF-protected logout (204), and session rejection after logout (401). The temporary account/data were never written to the permanent DB.
- The backend CSV export regression passed independently (1 passed). The full backend suite completed in 2.62 seconds: **43 passed, 1 skipped, 0 failed, 0 timed out** (19 subtests). The sole skip is the existing Redis integration test, whose explicit reason is `CI Redis service is not configured`; no test was manually skipped or weakened.

### Frontend/browser and final gate

- `npm test`: **34 passed, 0 skipped, 0 failed** (frontend and firmware source-contract tests). `npm run build` passed with `VITE_DATA_MODE=live` and the local backend origin; TypeScript and Vite completed successfully.
- The integrated browser loaded `/app/dashboard` in live mode. Requests through the Vite proxy to `/api/v1/health` and `/api/v1/ready` returned `ok`. An authenticated browser session against the disposable DB rendered the isolated persisted workspace; sign-out returned to the sign-in form. The browser was then restored to the permanent DB and left on its sign-in screen, which is expected because that newly migrated database contains no provisioned user. The current live-mode sign-in baseline was captured inline in the Codex session; no screenshot file was added to the repository.
- No secrets were printed or `.env` values changed. PostgreSQL data and the existing Docker volume were preserved.

**Final Phase 0 verdict: PASS.** The roadmap's baseline, migration, schema, API readiness/smoke, frontend build and contract gates are verified. The optional Redis integration test remains skipped because no Redis test service is configured; it is explicitly reported above and is not a destructive or failed test.

