# Phase 8 — final software acceptance and handover

This extension to the original Phase 0–7 roadmap covers remaining software acceptance checks. Updated 30 November 2026.

## Completed

- npm advisory audit identified two high-severity dependency findings. Compatible npm audit fix patches updated frontend/package-lock.json. Follow-up audit returned zero vulnerabilities.
- Frontend/firmware tests passed with 27 checks following dependency patching.
- Real HTTP workflow against isolated PostgreSQL passed task creation, start, completion and persisted retrieval with three lifecycle events.
- Analytics returned nine aggregate points. CSV export returned source-aware columns successfully. Notification preferences were read and saved through the authenticated API with CSRF protection.
- Results are recorded in Phase-8-Acceptance-Results.json. The test created a clearly named acceptance task in the isolated organization. This check used an administrator and an unassigned task. Assigned-worker and concurrent-transition HTTP checks remain open.

## Run and handover

From the repository root run backend/.venv/Scripts/python.exe tools/run_integrated_workspace.py. Open http://127.0.0.1:4174/app/dashboard and use the generated credentials in secrets/phase2-integration.json. The isolated cluster uses port 55432 and the API uses port 58000. Stop the launcher with Ctrl+C after use.

For physical ingestion, release the browser COM port and run tools/run_integrated_gateway.py with the actual --port and --firmware-version using the backend virtual environment. Calibration/score configuration instructions are in Integration-Phase-4.md. Device keys and account secrets remain in the ignored secrets directory.

## Remaining gates

Browser form/pagination/CSV visual acceptance, assigned-worker workflow, PostgreSQL transition concurrency, Python dependency audits, Redis integration, accessibility/mobile inspection and production TLS/proxy/observability remain open. Approved calibration/score bands and physical heater/reference checks remain project dependencies. This increment does not establish full production acceptance.

## Additional acceptance completed

Assigned-worker HTTP validation passed against isolated PostgreSQL using tools/verify_worker_workflow.py. Another worker was denied, absent CSRF was denied, and competing starts returned 200 and 409. The task completed with exactly three persisted lifecycle events. Isolated acceptance worker accounts and the test task are retained. Results are in Phase-8-Worker-Results.json.

Python dependency audit found advisories in dnspython, opentelemetry-api and pytest. The project environment was updated to dnspython 2.9.2, opentelemetry-api 1.45.2 and pytest 9.2.0. The development pytest requirement now requires the patched 9.x range. Follow-up pip-audit reported no known vulnerabilities. All ten backend modules passed with 43 tests, one Redis integration skip and 19 subtests under the updated pytest.

The Python audit covers the installed backend virtual environment, including audit-tool dependencies. dnspython/opentelemetry updates are installed transitive packages rather than new direct application dependencies. Fresh environments should run the existing CI advisory checks before release.

## Browser acceptance and responsive correction

The integrated browser loaded analytics, downloaded the CSV, cleared the previous report/export state on source-filter change and showed the empty simulation result. Browser task creation passed. Empty cancellation reason was rejected, then an entered reason persisted on cancellation. The isolated browser acceptance task is retained for inspection.

A 390 px viewport check found report-toolbar and header overflow. Scoped CSS now wraps controls and action buttons, constrains task form fields and retains scrollable tables. After the correction, document width measured 375 px within a 390 px viewport. This is a width/layout check rather than a full contrast or accessibility certification. The temporary viewport was reset. Browser CSV was downloaded to the user's Downloads folder.

## Follow-up reliability fixes

Report requests now use a generation guard across success, error and cleanup paths. A response that finishes after the room, time/source filter, or signed-in user changes is discarded and cannot trigger a stale CSV download or alter the new view's busy/error state. Changing report filters also resets loading state.

The Redis integration test no longer calls `FLUSHDB`. It generates a unique login identity and deletes only that test's rate-limit key during cleanup, so a configured Redis database can retain unrelated application data.

Verification on 30 November 2026: `npm run build` passed (TypeScript and Vite production build); Ruff passed on the Redis integration test. The Redis integration test exited successfully as skipped because `IOTSENSE_TEST_REDIS_URL` is not configured. Attempting `docker info` confirmed Docker Desktop's Linux engine pipe is unavailable. A combined backend settings-test run stalled during its first test and was stopped; it is inconclusive and is not reported as passing. A physical Redis integration run and the broader backend checks remain open.
