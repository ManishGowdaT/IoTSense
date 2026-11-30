# IoTSense Release Runbook and Phase 7 Acceptance Checklist

This runbook describes the release checks for the current major-project demonstration. It does not certify the system for public production deployment. Database commands below are operational instructions; they were not executed as part of this code change.

## CI gates

`.github/workflows/ci.yml` runs on pull requests, pushes to `main`, and weekly. It checks frontend tests/build/dependency advisories; backend tests, focused static checks and dependency advisories; gateway and firmware-contract tests; a pinned ESP32 firmware compile; and a PostgreSQL migration upgrade/downgrade/re-upgrade against a disposable CI database.

CI runs do not touch a developer's local database or hardware. Review dependency audit findings before release instead of suppressing them without a recorded reason.

## Production configuration

Set `APP_ENV=production` only behind a reverse proxy configured for HTTPS. The API rejects production settings unless:

- `SECURE_COOKIES=true`;
- `CORS_ORIGINS` contains explicit HTTPS origins, without wildcards;
- `ALLOWED_HOSTS` contains explicit hostnames, without wildcards or URL schemes; and
- `DATABASE_URL` points to PostgreSQL with a non-example password; and
- `RATE_LIMIT_STORE_URL` points to an authenticated remote Redis deployment using TLS (`rediss://`).

The API applies host filtering, `nosniff`, frame denial, no-referrer, no-store API responses, and HSTS in production. Keep `.env` and secret files out of source control. Use the deployment platform's secret manager; do not use the local Compose password outside a private development environment. Terminate TLS at the trusted proxy, restrict database network access, and give the app a least-privilege database account.

Redis login throttling is shared across API workers and fails closed on a Redis error. Keep edge/network throttling enabled as a separate layer. Do not trust arbitrary forwarded IP headers; configure the reverse proxy and application proxy-header trust together. A production rollout remains blocked on external backup/restore rehearsal, full observability/alerting, TLS/proxy verification, and hardware acceptance.

## Migration rehearsal

Before applying a migration to a real environment:

1. Take a database backup and verify `pg_restore --list` can read the archive.
2. Restore it to an isolated temporary PostgreSQL database.
3. Run `alembic current`, `alembic upgrade head`, and the API test suite against the restored copy.
4. Verify live readings, score evidence, incidents, cleaning events and notifications remain queryable.
5. Record schema revision, duration, errors and row-count checks before scheduling production maintenance.

Rehearse with a PostgreSQL account that can read the source and create a **new, empty database** on an isolated PostgreSQL instance. Put credentials in a protected `.pgpass` file (or use the platform secret manager); do not put passwords in command arguments, shell history, or this document. Replace the example host, port, and database names before running. Keep the source and restore database names visibly different and verify them with the DBA first.

The commands below are for Bash. They create a dated target database and restore into it; they never drop or overwrite a database. If a command fails, stop and investigate rather than retrying against another target. Preserve the dump and its checksum as release evidence.

```sh
set -euo pipefail

BACKUP_HOST="db.example.internal"
BACKUP_PORT="5432"
SOURCE_DB="iotsense"
RESTORE_DB="iotsense_restore_check_$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP_FILE="iotsense-pre-release-$(date -u +%Y%m%dT%H%M%SZ).dump"

# Confirm source identity before taking the backup.
psql --host "$BACKUP_HOST" --port "$BACKUP_PORT" --username backup_operator \
  --dbname "$SOURCE_DB" --no-psqlrc --tuples-only --command \
  'SELECT current_database(), inet_server_addr(), version();'

pg_dump --host "$BACKUP_HOST" --port "$BACKUP_PORT" --username backup_operator \
  --dbname "$SOURCE_DB" --format=custom --no-owner --file="$BACKUP_FILE"
pg_restore --list "$BACKUP_FILE" > "${BACKUP_FILE}.toc"
sha256sum "$BACKUP_FILE" > "${BACKUP_FILE}.sha256"

# Create a fresh destination on an isolated restore instance. Use a distinct
# restore host/role if the environment provides one.
RESTORE_HOST="restore-db.example.internal"
RESTORE_PORT="5432"
createdb --host "$RESTORE_HOST" --port "$RESTORE_PORT" \
  --username restore_operator "$RESTORE_DB"

pg_restore --host "$RESTORE_HOST" --port "$RESTORE_PORT" \
  --username restore_operator --dbname "$RESTORE_DB" \
  --no-owner --exit-on-error "$BACKUP_FILE"

# Confirm schema version and that expected application tables exist.
psql --host "$RESTORE_HOST" --port "$RESTORE_PORT" --username restore_operator \
  --dbname "$RESTORE_DB" --no-psqlrc --command \
  "SELECT current_database(); SELECT version_num FROM alembic_version;"
psql --host "$RESTORE_HOST" --port "$RESTORE_PORT" --username restore_operator \
  --dbname "$RESTORE_DB" --no-psqlrc --command \
  "SELECT schemaname, tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;"
```

The `createdb` command requires a protected `.pgpass` entry for the selected host, port, user, and maintenance database. Add a separate `.pgpass` entry for `RESTORE_DB` before running `pg_restore` and `psql`; the wildcard database field in `.pgpass` may be used if policy permits. Do not use `--clean`, `--create`, or a production database as the restore target. After the application-level checks and evidence review, remove the disposable database only through the approved DBA cleanup process. Store backups encrypted, restrict access, define retention, and test point-in-time recovery separately.

## Role and access checks

| Role | Read scoped workspace | Acknowledge/resolve incident | Create/assign task | Start/complete task |
|---|---:|---:|---:|---:|
| Super Admin | All organizations | Yes | Yes | Yes |
| Facility Admin | Own organization | Yes | Yes | Yes |
| Maintenance Staff | Own organization | Yes | No | Assigned task only |
| Viewer | Own organization | No | No | No |

For every write, verify missing/invalid CSRF tokens fail. Verify a user from organization A receives `404` for organization B's incident, task, washroom history and notification. Revoke a device key and verify telemetry using it returns `401`.

## Live demonstration and soak checklist

These steps require the physical ESP32 and a provisioned development service; they are **not locally verified** here:

1. Record ESP32 board, firmware hash/version, Arduino core and library versions, wiring and voltage-divider values.
2. Capture at least 30 minutes of serial output and compare MQ raw ADC values against the browser display for the same frames.
3. Disconnect USB, hold serial open elsewhere, reconnect, reboot the ESP32, and verify stale/missing states clear only after a new frame.
4. Verify missing, invalid, stale, simulated and uncalibrated observations stay visibly distinct and cannot yield a false hygiene score.
5. Cause a controlled, approved calibration alert; check only one incident and one notice per eligible user are created across retries.
6. Acknowledge the incident, assign a task, start and complete it as the assigned worker; reload the browser and verify the audit/event history persists.
7. Export analytics; reconcile rows to stored observations and check UTC timestamps, units, quality and source.
8. Check keyboard navigation, focus visibility, labels, contrast and narrow-screen behavior with browser accessibility tooling.

## Recovery notes

- Preserve the gateway SQLite outbox while it has pending rows. Do not edit queued sequences manually.
- Keep the previous firmware binary/source and database backup until the new release is accepted.
- If a release fails, disable telemetry at the gateway, keep the database intact, restore only into an isolated database first, and collect request IDs plus migration output for investigation.
