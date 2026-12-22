# Hybrid Phase 7 — Cause Identification

**Status:** Software implementation complete. Acceptance is pending live API/database verification and approved site calibration. No physical or research acceptance is claimed.

**Date:** 22 December 2026

## Implemented

- Added a conservative cause-identification service and attached its structured result to each organization-scoped washroom item in `GET /api/v1/washrooms/live`.
- Local MQ-135 findings require a fresh, valid relative index and an explicitly approved calibration with valid baseline and attention anchors. The only conclusion is whether the relative response is above or at/below that baseline. It does not identify a gas, odor source, cleanliness, or pathogen.
- MQ-3 readings remain uncalibrated response evidence. They cannot establish cleaning-agent presence or cleaning completion.
- Missing, invalid, uncalibrated, stale, or otherwise unusable physical evidence is represented as a data-quality finding and does not create a local cause indicator.
- Persisted Open-Meteo weather/AQ values are returned in a separate `external_context` collection with provider, scope, unit, observation time, quality, and evidence ID. Their interpretation explicitly says they are modeled outdoor facility context and not evidence of indoor conditions or cause.
- External observations do not change local findings, score, alert, or cleaning evidence. Latest-per-provider/metric selection is database-bounded by grouped observation timestamps.
- No schema, firmware, frontend design, scoring algorithm, alert rule, or cleaning workflow was changed.

## Files changed

- `backend/app/services/cause_identification.py`
- `backend/app/api/washrooms.py`
- `backend/tests/test_cause_identification.py`
- `backend/tests/test_live_washrooms.py`
- `docs/phase-7/Hybrid-Cause-Identification-Record.md`
- `docs/phase-0/Hybrid-Environment-Implementation-Plan.md`

The pre-existing `docs/phase-7/Implementation-Record.md` describes the earlier roadmap’s frontend integration work and is retained as historical documentation.

## Verification

- Focused cause-identification and washroom-response tests: **17 passed**.
- Full backend suite: **142 passed, 2 skipped, 19 subtests passed**.
- Ruff on the new cause service and its tests: **passed**.
- No provider fetch, database migration, running API/browser check, firmware compile, or physical hardware test was performed in this phase.

## Acceptance remaining

- Verify the response against the configured PostgreSQL database after migration `0008` has been applied in the user’s local environment.
- Confirm facility scoping and latest-context output in the authenticated live application.
- Approve calibrated MQ-135 baseline/attention values before any elevated local indicator can be emitted. No values were invented.
- Continue to treat external context as modeled outdoor data and keep it out of local contamination causes and scores.
- Physical ESP32 and sensor verification remains pending.
