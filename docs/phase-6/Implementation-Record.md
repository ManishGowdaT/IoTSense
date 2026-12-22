# Phase 6 Implementation Record — Alert State Machine

**Status:** Code implemented. CI has verified migrations through 0007 and concurrent incident-opening serialization on disposable PostgreSQL. Phase 6 acceptance remains pending approved live calibration and physical threshold/recovery evidence.

**Date:** 1 December 2026

## Behavior implemented

- Added persistent per-washroom alert state and timer storage. A PostgreSQL row lock serializes evaluations for the same washroom; a unique washroom constraint and stable incident episode key prevent duplicate state/incident creation.
- Live alert evidence is limited to a registered MQ-135 `relative_index` observation from `live_hardware` with an approved, versioned calibration, explicit alert index/severity, unit `1`, finite 0–100 value, and fresh timestamp. Raw ADC counts, BME-only readings, sample/simulated data and unapproved calibration cannot open alerts.
- A signal at/above the approved alert index must persist for 120 seconds. Valid evidence must arrive no more than 30 seconds apart during that interval; larger gaps restart the timer. The incident retains its evidence interval and calibration version in the deduplication key.
- Recovery is signal below the same explicit alert threshold for 120 seconds with the same continuity requirement. It closes the incident with a `recovered` event. This is sensor-indicator recovery, not cleaning verification.
- Invalid, missing, stale or uncalibrated evidence moves alert evaluation to `unavailable` and clears pending timers. It never automatically resolves an active incident. On recovery of valid evidence, the persisted active incident resumes evaluation.
- A lifespan-managed worker checks every 30 seconds and marks states unavailable after 300 seconds without fresh evidence. The worker is safe to run in multiple API processes using `FOR UPDATE SKIP LOCKED`.
- The existing `hygiene-v1` default remains unchanged. The paper fusion engine still has no approved site alert bands; it does not generate operational incidents by itself.

## Files changed

- `backend/app/services/alert_state_machine.py` — validity gate, persistence, transitions and stale-state sweep.
- `backend/app/api/telemetry.py` — replaces immediate single-reading incident creation with state-machine transitions and retains notification/audit on confirmed opening.
- `backend/app/main.py` — starts and shuts down the periodic stale-state sweep safely.
- `backend/app/models/entities.py`, `backend/app/models/__init__.py` — durable `WashroomAlertState` model.
- `backend/migrations/versions/0005_washroom_alert_state.py` — additive migration for timer/state storage.
- `backend/tests/test_alert_state_machine.py` — timer, restart, unavailable, recovery, stale and deduplication coverage.
- `backend/tests/test_telemetry_ingestion.py` — verifies alerts wait for sustained readings.
- `docs/phase-6/Implementation-Record.md` — this record.
- `docs/phase-0/phase-status-crosswalk.md`, `docs/audits/IoTSense_Complete_Phase_Wise_Implementation_Plan.md` — current roadmap status.

## Software verification

- Focused alert and telemetry tests: **16 passed** using `backend/.venv/Scripts/python.exe -m pytest tests/test_alert_state_machine.py tests/test_telemetry_ingestion.py -q --tb=short`.
- Full backend suite: **83 passed, 1 skipped, 19 subtests passed**. The skip is the existing optional shared Redis integration.
- Ruff passed on new state-machine/model/migration/tests and app lifecycle files. The touched legacy telemetry route/tests passed with the repository's existing FastAPI `B008` and `E501` exceptions applied.
- PostgreSQL Alembic offline SQL generation reaches revision `0005_washroom_alert_state` and includes the new table and uniqueness constraint.
- GitHub Actions backend CI has since run migrations through `0007` on its disposable PostgreSQL service, checked ORM/schema parity, downgraded to `0003`, upgraded to head, and checked parity again. This verifies migration `0005` executes in the CI PostgreSQL environment; it does not verify lock contention or the user's retained database.
- The opt-in `test_postgres_alert_concurrency.py` integration check runs only against CI's explicitly named disposable local PostgreSQL database and a unique temporary schema. Two concurrent sessions evaluating the same persisted deterioration produce exactly one incident and one `created` event; both return the same incident ID. GitHub Actions passed this test as part of **94 backend tests** on 2 December 2026. The test drops only its generated schema.
- The local SQLite suite still does not exercise row locks. The dedicated disposable-PostgreSQL integration check now verifies concurrent alert-opening serialization. The user's database and multi-process stale-worker deployment were not used or changed.
- Migration 0005 was not applied to the user's database. Do not infer its state from CI; query Alembic current before any local upgrade.
- No approved real calibration or physical threshold/recovery behavior was verified. No physical or research result is claimed.

## Acceptance remains pending

To enable the feature in the local project, from PowerShell run `cd "C:\Users\Manish gowda\Downloads\IoTSense\backend"` followed by `..\.venv\Scripts\python.exe -m alembic upgrade head`. This is an additive migration; do not reset the database.

CI has verified migration 0005 and concurrent alert opening on disposable PostgreSQL. To complete Phase 6 acceptance, exercise 120-second deterioration, recovery and device silence against approved live sensor evidence; verify alert, unavailable, recovered events and notifications across API restart. Phase 6 remains unaccepted until calibration and live behavior are approved and verified.

