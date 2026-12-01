# Phase 7 Implementation Record — Frontend Integration

**Status:** Frontend integration implemented; Phase 7 acceptance remains pending a live authenticated workspace check with the configured PostgreSQL service, role accounts, and persisted ESP32/gateway telemetry.

**Date:** 1 December 2026

## Implementation

- The frontend now defaults to `VITE_DATA_MODE=live` in runtime configuration, Vite configuration and the environment example. The existing sample/USB preview remains opt-in using `VITE_DATA_MODE=sample`; it is not mixed into the authenticated API workspace.
- The authenticated workspace uses the existing cookie session and organization-scoped APIs for current washrooms, dashboard, telemetry, alerts, tasks, notifications, history, analytics and CSV export. It continues to poll and labels source, units, quality and timestamps.
- The live path shows login, loading, API error, waiting-for-device, reporting/degraded and stale states without substituting preview measurements. Existing server-side role/tenant authorization remains authoritative; frontend permission helpers are regression-tested for management versus read/operations screens.
- When an authenticated request returns 401, prior tenant-scoped workspace data is cleared before the login screen is shown, preventing stale data from remaining visible if another account signs in.
- Local run instructions now distinguish the integrated gateway/API workflow from direct browser USB preview. The frontend never receives the device key.
- No API, database schema, authentication, telemetry ingestion or visual redesign changes were made in this phase.

## Files changed

- `frontend/src/shared/config/env.ts` — live mode default.
- `frontend/src/features/live/PersistedWorkspace.tsx` — clear tenant-scoped API state when a session expires.
- `frontend/vite.config.ts` — matching live fallback and existing mode validation.
- `frontend/.env.example` — live default and sample-mode instructions.
- `frontend/README.md` — separate authenticated live and browser USB preview instructions.
- `frontend/tests/live-access.test.mjs` — role visibility tests.
- `frontend/tests/live-integration.test.mjs` — live default, API-only live path and status contract checks.
- `docs/phase-0/phase-status-crosswalk.md` — Phase 7 status.
- `docs/audits/IoTSense_Complete_Phase_Wise_Implementation_Plan.md` — current roadmap summary.
- `docs/phase-7/Implementation-Record.md` — this record.

## Verification

- Frontend and firmware contract suite: **42 passed, 0 skipped** (`npm test` from `frontend`).
- Frontend production build passed (`npm run build`, TypeScript and Vite).
- Focused backend API authorization/tenant tests passed: **18 passed** (`test_live_washrooms.py`, `test_operations.py`, `test_identity_provisioning.py`).
- `git diff --check` passed.
- No live browser sign-in, configured database request or gateway/ESP32 delivery was performed in this turn. Tests verify frontend contracts and existing backend API behavior, not a running deployment.

## Acceptance remains pending

Start the configured local backend/database; sign in separately as facility admin, maintenance staff and viewer; verify each account sees only its organization and only permitted actions; confirm dashboard and sensor cards update from persisted readings, stale state appears after a disconnect, API failures remain visible without demo substitution, history/analytics/export reconcile to persisted records, and sign-out clears the session. Then verify the configured gateway delivers a physical ESP32 event through the authenticated API. The source-only USB preview is not evidence of persisted live integration.
