# Phase 3 progress: persisted reads and live workspace

## Implemented in this increment

- Added authenticated `GET /api/v1/washrooms/live`, which returns active washrooms in the signed-in user's organization (platform-wide only for `super_admin`), assigned devices, each room's newest persisted telemetry event/readings, and the latest persisted hygiene score if one exists.
- Added organization-scoped `GET /api/v1/washrooms/{washroomId}/history` with required timezone-aware `from`/`to`, a 31-day maximum range, and bounded page/page_size pagination.
- Added authenticated `GET /api/v1/dashboard` with persisted washroom scores, online/fresh device state, active incident counts and a source-state summary; no score or alert is inferred from raw ADC values.
- Values include raw stored number, unit, quality, source mode, observation/receipt times, sequence and firmware provenance. Missing sensor values remain unavailable. No score is synthesized by the frontend.
- Added the `VITE_DATA_MODE=live` frontend branch with cookie session check, backend login/logout, CSRF-protected logout, a North Wing · Washroom 1 live view, five-second refresh, device freshness status, and value/source/quality labels.
- Added a Vite `/api` development proxy to `http://127.0.0.1:8000`, configurable through `VITE_BACKEND_ORIGIN`; this keeps local auth cookies same-origin from the frontend's perspective.
- Kept the existing sample workspace as the default mode. Device credentials remain gateway-only.
- Documented the route and live-mode setup; updated the OpenAPI contract.

## Verification

- Backend unit/in-memory SQLite tests: 14 passed. These cover organization isolation, super-admin scope, exact stored MQ ADC, persisted dashboard scores/source/device/alert state, facility filters, sample/live isolation, bounded paginated history and existing ingestion/auth-sequence behavior.
- Frontend tests: 13 passed.
- Frontend TypeScript and production Vite build passed.
- OpenAPI YAML parses; backend Python compilation passed; `git diff --check` passed.

## Phase 3 remains in progress

The code-level read path is implemented, but acceptance requires a separate configured PostgreSQL development database, migrated schema, active login, provisioned device, running USB gateway, and physical ESP32 data. That environment was not started or changed in this increment. Broader page-by-page fixture replacement remains outstanding. Do not mark Phase 3 complete until an ingested physical reading is queried and displayed after reload and cross-organization denial is verified over HTTP.
