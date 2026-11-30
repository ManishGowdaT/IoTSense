# IoTSense Phase 6 Progress — Analytics, CSV, and Notifications

## Implemented

- Added authenticated, organization-scoped analytics over stored telemetry and hygiene scores. Filters include UTC time range (maximum 31 days), 5-minute/hour/day buckets, facility, washroom, and source mode.
- Aggregates preserve washroom, metric/algorithm version, unit, source mode, quality, sample count, and null values. Empty buckets are omitted; the report does not interpolate readings.
- Results are paginated, and summaries include incidents opened/resolved, completed tasks, incident acknowledgement response time, cleaning-task duration, and device reporting coverage.
- Added CSV export with UTC timestamp, washroom ID, metric/algorithm, value, unit, quality, source, and sample count. CSV export is limited to 7 days and 50,000 aggregate points.
- Added per-user in-app incident notifications, unread/read state, event preference control, and validated quiet-hours preferences. Notification rows are committed with their incident and have a unique per-user event key, so a repeated telemetry delivery cannot create duplicate notices.
- Extended the live workspace with the stored analytics report, CSV action, incident notification list, read action, and incident-notification preference control.
- Updated `backend/openapi.yaml` and added migration `0004_in_app_notifications`.

## Validation

- Backend test suite: `32 passed` with in-memory SQLite fixtures.
- Ruff check passed for the Phase 5/6 API, migration and focused test files.
- Frontend TypeScript and Vite production build passed.
- OpenAPI YAML parsed, API paths registered, and Alembic history ends at `0004_in_app_notifications`.
- No PostgreSQL database was started or migrated during implementation.

## Measurement and delivery limits

- Device reporting coverage means a configured device submitted at least one accepted event during the selected interval; it is not uptime.
- Quiet-hours preferences are stored for future email delivery. In-app incident notifications are immediate. Email sending and its retry worker are not enabled; no delivery is claimed.
- Numeric score history appears only when the score engine produced a numeric value from approved calibration and score bands.
