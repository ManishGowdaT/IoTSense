# Phase 5 — Facility environment persistence

## Implementation

- Added additive Alembic migration `0008_facility_environment_observations` and the matching SQLAlchemy model. Existing device telemetry tables are unchanged.
- The new table stores one row per facility, provider, metric and provider observation time. It includes provider scope, numeric value, unit, quality, provider and retrieval timestamps, provider interval, requested coordinates and provider-grid coordinates.
- Database checks constrain providers and scope, valid quality values and interval. A value is required for `valid` and `stale` metrics and prohibited for `missing` and `invalid` metrics.
- Added `persist_environment_snapshot` with PostgreSQL and SQLite conflict-safe inserts. Repeated provider samples are ignored through the unique facility/provider/metric/observed-time key.
- Persistence requires an explicit facility and organization pair and verifies the facility belongs to that organization. The trusted configured-facility helper derives the organization from the facility row.
- Automatic application persistence is opt-in through both `EXTERNAL_WEATHER_ENABLED=true` and `EXTERNAL_ENVIRONMENT_FACILITY_ID`. The facility ID is intentionally blank/commented in `.env.example` because the provisional coordinates have not been tied to a confirmed facility. With no ID, context stays in memory and no DB writes occur. Provider acquisition and API operation remain independent of persistence failures.

## Verification

- Persistence/context focused tests: **16 passed**.
- Changed-file Ruff checks passed.
- Backend suite: **134 passed, 2 skipped, 19 subtests passed**.
- PostgreSQL conflict-safe insert SQL compiles locally, though it was not executed against a PostgreSQL server.
- Alembic offline SQL generation succeeded through migration `0008_facility_environment_observations`.
- A live PostgreSQL migration was not run. Docker Desktop's Linux engine is unavailable, and no local `postgres` process was found. No migration was applied to any existing database, and no application data was changed.

## Acceptance status

Persistence code, model parity and offline migration generation are implemented and tested locally. Phase 5 database acceptance remains **pending** an upgrade/rollback/re-upgrade test against a fresh disposable PostgreSQL database. Before enabling automatic persistence, set `EXTERNAL_ENVIRONMENT_FACILITY_ID` to the verified facility UUID whose location matches the configured coordinates. Do not use a production or existing development database as the disposable migration target.
