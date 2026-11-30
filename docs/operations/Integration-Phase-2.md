# Integration Phase 2 — PostgreSQL and gateway rehearsal

Verified 7 November 2026 against a dedicated workspace-local PostgreSQL 18 cluster on loopback port 55432 and a temporary API on port 58000. Database name is iotsense_phase2. The existing Windows PostgreSQL service remains a separate instance.

## Reproduce

From the project root, run the following with the existing backend virtual environment and installed PostgreSQL 18 binaries.

```powershell
./backend/.venv/Scripts/python.exe tools/phase2_integration.py
```

The script creates a SCRAM-authenticated cluster under output/phase2-postgres on first use, applies the existing Alembic migrations and idempotently seeds an isolated organization, facility, administrator and North Wing · Washroom 1. Each run provisions a new dedicated replay device through the authenticated device API. This keeps replay receipt times and device-key revocation tests independent between runs. It stops the temporary API and cluster on exit and preserves the database for later inspection.

Generated database/login credentials and the last test device key are stored under ignored secrets/phase2-integration.json. Treat that file as local private configuration. The final test revokes the device key. Phase 3 must provision an active operational device key when starting a continuous workspace. Login credentials are generated locally rather than fixed in documentation.

The script requires exclusive use of ports 55432 and 58000. It inspects its own PostgreSQL data directory and reuses its cluster after an interrupted run. Windows daemon subprocess output is written to files to avoid inherited-pipe hangs. Runtime logs and outbox databases remain local ignored artifacts.

## Evidence

- Existing migrations applied successfully to the isolated PostgreSQL database.
- Real HTTP readiness, user login and CSRF-protected device provisioning passed.
- 33 saved physical frames were submitted directly and retried identically.
- Another 33 events traversed the durable gateway outbox, reopened from disk before delivery, then were submitted and retried.
- Exactly 66 events persisted for the dedicated test device. Original MQ counts matched the database rows.
- After acknowledgement, reopening/replaying the same source frames produced no pending events.
- Revoking the device key through the authenticated API caused subsequent device-authenticated access to return HTTP 401.
- The stored-data live read API returned successfully.

The payload metadata marks integration_replay and original_wall_clock_unknown. Observation time in this isolated rehearsal is the mapping/replay clock. Saved values retain their original sensor counts. The existing API source classification is live_hardware because these are recorded physical frames, so the replay is confined to the isolated test database and identified through metadata.

Machine-readable results are in docs/operations/Phase-2-Integration-Results.json. Existing gateway unit tests additionally cover queue limits, sequence reseeding protection, reboot sequence behavior, changed-replay conflicts, invalid records and local/remote URL policy.

## PostgreSQL issue corrected

Real foreign-key enforcement exposed dependent sensor_readings inserts before the telemetry_events parent. Ingestion now flushes the parent first within the same transaction and retains the existing rollback/idempotency handling. This requires no schema change. The isolated rehearsal is a regression check for this ordering issue.

## Acceptance status

Phase 2 software/service integration passes for recorded-frame replay, authenticated ingestion and durable outbox behavior. Fresh physical serial acquisition remains deferred at the user's request. A continuously running provisioned API/gateway and the authenticated browser journey are the next Phase 3 increment. PostgreSQL backup/restore, production Redis and hosted deployment remain later release gates.

Files added or updated in this increment are tools/phase2_integration.py, backend/app/api/telemetry.py, .gitignore, this record and the machine-readable results. The existing backend environment file and schema definitions were preserved.
