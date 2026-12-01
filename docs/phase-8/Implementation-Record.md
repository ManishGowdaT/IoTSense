# Phase 8 implementation record

**Date:** 1 December 2026  
**Roadmap:** `docs/audits/IoTSense_Complete_Phase_Wise_Implementation_Plan.md`  
**Status:** Software workflow implemented; acceptance remains pending.

## Changes

- Added append-only `CleaningConfirmation` records and PostgreSQL migration `0006_cleaning_confirmations`.
- Added `POST /api/v1/cleaning/tasks/{task_id}/confirm`. Only a facility or super administrator may inspect; the task must be staff-completed. The assigned cleaner and recorded completion actor are rejected as verifiers. Outcomes are `confirmed` and `rework_required`; a nonblank inspection note is required. Confirmation also creates a cleaning event and an audit log entry.
- Added `GET /api/v1/cleaning/recovery`. Organization-scoped results report confirmation records and `eri-v1`: coverage of confirmed cleanings followed by a valid, physical, classified-clean stored hygiene score, plus median recovery seconds among observed cases. Invalid, simulated, uncalibrated, missing and non-clean results are excluded. No qualifying score means “not observed,” never an inferred recovery.
- Added the inspection/rework actions and ERI summary to the existing authenticated cleaning operations workspace. The interface design and navigation remain intact.
- MQ-3 is not used as an independent cleaning confirmation or as the sole recovery criterion.

## Verification

- `backend/.venv/Scripts/python.exe -m pytest backend/tests/test_operations.py -q`: 6 passed, including independent verifier enforcement, rework reopening, task state enforcement and rejection of simulated/uncalibrated recovery evidence.
- `frontend/npm test -- --run`: 42 passed.
- `frontend/npm run build`: TypeScript check and Vite production build passed.
- PostgreSQL migration execution, role-separated acceptance in a running browser, and recovery calculations from approved calibrated physical field scores were not performed in this implementation run.

## Acceptance gates still open

1. Apply migration 0006 to a disposable PostgreSQL database and verify Alembic upgrade/schema parity before applying it to any retained database.
2. Complete a task as the assigned staff member, verify that same staff member cannot self-confirm, then confirm or request rework as a different authorized facility reviewer. Check both the event history and audit log.
3. Verify ERI remains unavailable/zero-coverage before qualifying observations and only records the first subsequent valid live classified-clean backend score after independent confirmation. Confirm simulation and invalid-quality records remain excluded.
4. Complete the Phase 5 calibration/score-band and Phase 6–7 acceptance gates on which operational score-based recovery evidence depends.
5. Perform live multi-role/browser verification. No physical hardware behavior or research outcome is claimed by this software record.
