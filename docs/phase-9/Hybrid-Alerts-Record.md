# Hybrid Phase 9 — Alerts and Source Health

**Status:** Software implementation and regression verification complete. Operational acceptance remains pending live database/API and physical-device verification.

**Date:** 22 December 2026

## Implemented and reviewed

- Alert evaluation uses accepted `live_hardware` MQ-135 relative-index observations only. Rejected events, simulations, missing or invalid data, evidence without approved calibration, and stale observations cannot start or continue a local incident.
- Alert configuration requires explicitly approved, versioned calibration with valid baseline, attention, alert-threshold, and severity fields.
- Deterioration and recovery remain sustained and continuous. A calibration-version change restarts a pending deterioration interval so evidence from different calibration versions cannot be combined.
- Per-washroom alert state is persisted; open incidents are linked to the state machine to prevent duplicate episodes. Existing in-app notifications are created only when an incident opens, with per-user preferences and unique event keys preserved.
- Missing or stale physical evidence marks alert evaluation `unavailable`. It does not resolve an active incident or create a contamination alert.
- Modeled weather/AQ context, MQ-3, cleaning trends, and simulation are not alert inputs.
- No schema migration, frontend redesign, provider integration, or firmware change was made.

## Files changed

- `backend/app/services/alert_state_machine.py`
- `backend/tests/test_alert_state_machine.py`
- `docs/phase-9/Hybrid-Alerts-Record.md`
- `docs/phase-0/Hybrid-Environment-Implementation-Plan.md`

The existing `docs/phase-9/Implementation-Record.md` documents prior research work and is retained unchanged.

## Verification

- Alert and notification tests: **10 passed**.
- Full backend suite: **151 passed, 2 skipped, 19 subtests passed**.
- Ruff on the alert state machine and its regression tests: **passed**.
- Regression coverage includes rejected events, calibration-version continuity reset, sustained deterioration/recovery, stale and invalid behavior, simulation isolation, and incident creation that drives notifications.
- No live PostgreSQL/API or browser session, migration, physical hardware, or end-to-end notification delivery was tested.

## Acceptance remaining

- Verify state-machine behavior against the configured PostgreSQL database after its migration chain is current.
- Confirm approved production MQ-135 calibration metadata and thresholds. No threshold or calibration was invented here.
- Verify source-health status and in-app notification delivery using accepted device telemetry, including disconnect/reconnect behavior.
- Physical hardware and operational acceptance remain pending.
