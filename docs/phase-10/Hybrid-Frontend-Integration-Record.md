# Hybrid Phase 10 — Frontend Integration

**Status:** Frontend software integration complete. Live authenticated application acceptance remains pending.

**Date:** 22 December 2026

## Implemented

- The authenticated persisted washroom view consumes the existing `/washrooms/live` cause-indicator contract. Facility-level weather/AQ entries are displayed in a distinct **External facility context** section with provider, modeled-outdoor scope, quality, timestamp, value, and unit.
- The page explicitly says modeled outdoor context is separate from indoor sensor measurements and hygiene scoring. The UI does not call the provider directly, relabel external values as BME680, or mix them with physical sensor cards.
- Local cause indicators and data-quality findings are shown separately with source and quality. The existing conservative wording is retained.
- Cleaning recovery items show the Phase 8 MQ-135 trend status, pre/post sample counts, and its sensor-only interpretation. The separate ERI and independent-inspection outcomes remain visible.
- Incident rows show source mode. Existing telemetry history, analytics, CSV, and research-export controls continue to identify source and quality. Analytics UI now states that device exports exclude modeled outdoor context.
- No UI redesign, backend/API change, database migration, provider client, simulation fallback, or firmware change was made.

## Files changed

- `frontend/src/features/live/PersistedWorkspace.tsx`
- `frontend/src/styles.css`
- `frontend/tests/live-integration.test.mjs`
- `docs/phase-10/Hybrid-Frontend-Integration-Record.md`
- `docs/phase-0/Hybrid-Environment-Implementation-Plan.md`

## Verification

- Frontend plus firmware-contract tests: **48 passed, 0 failed**.
- TypeScript and Vite production build: **passed**.
- No live authenticated browser/API/database session or provider fetch was performed. No firmware upload or physical hardware acceptance was performed.

## Acceptance remaining

- Verify actual `/washrooms/live` payload integration with the configured database, including external context absent, valid, and stale states.
- Verify washroom filters and organization scoping in the authenticated UI.
- Verify CSV and research exports against the intended operational/research consumers. Modeled context remains intentionally excluded from device telemetry exports.
- Complete the pending PostgreSQL migration/readiness gates, approved sensor calibration, and physical device checks before overall project acceptance.
