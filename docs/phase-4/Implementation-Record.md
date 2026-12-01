# Phase 4 Implementation Record

**Status:** Characterization workflow implemented; Phase 4 acceptance remains pending real site evidence and authorized approval.

**Date:** 1 December 2026

## Scope delivered

- Added `backend/scripts/characterize_calibration.py`, a standard-library CSV fitter for MQ-135 `relative_index` observations from one registered sensor and one facility.
- The fitter requires independently assigned `control_low` / `control_high` reference labels, valid live-hardware development observations, timezone-aware timestamps, and at least three distinct sessions per condition. It rejects simulated, missing, invalid, stale, warming-up, held-out, mixed-site, mixed-sensor, duplicate-ID, and non-increasing-response data.
- The deterministic fit is the median of per-session medians. The pending candidate includes the source CSV SHA-256, dataset/protocol versions, session/observation/labeler counts, session-median MAD, response direction, and a content-derived calibration version.
- Candidate output is created as a new file and can never itself approve or apply calibration. Updated `backend/scripts/configure_calibration.py` validates provenance and binds a characterized candidate to its original registered facility and sensor before an explicitly requested apply operation. Legacy reviewed calibration files remain supported.
- Updated Phase 4 operator instructions and this roadmap's current status crosswalk.

## Files changed

- `backend/scripts/characterize_calibration.py` — new development-only characterization CLI.
- `backend/scripts/configure_calibration.py` — characterized-candidate provenance and target-scope validation.
- `backend/tests/test_characterize_calibration.py` — targeted deterministic fit, input rejection, approval and binding tests.
- `docs/operations/Integration-Phase-4.md` — evidence preparation, fitting and review instructions.
- `docs/phase-0/phase-status-crosswalk.md` — current phase evidence and acceptance boundary.
- `docs/audits/IoTSense_Complete_Phase_Wise_Implementation_Plan.md` — roadmap status update.
- `docs/phase-4/Implementation-Record.md` — this record.

## Software verification

- Focused regression command: `python -m pytest tests/test_characterize_calibration.py tests/test_calibration_configuration.py -q` — **15 passed**.
- Formatting/lint command: `python -m ruff check scripts/characterize_calibration.py scripts/configure_calibration.py tests/test_characterize_calibration.py` — **all checks passed**.
- Full backend command: `python -m pytest -q --tb=short` — **59 passed, 1 skipped, 19 subtests passed**; the skip is the existing optional Redis integration.
- Unit-test rows are synthetic fixtures used only to test the fitter. They are not site measurements, calibration evidence, or evidence that the physical sensor's response direction is correct.
- No frontend, scoring policy, API, database schema, operational sensor data, calibration values, or score bands were changed.

## Acceptance remains open

No actual labeled site dataset was present or created. Therefore this implementation does **not** establish MQ-135 response direction in the washroom environment, select a valid baseline, verify denominators, approve a site calibration, or demonstrate operational score agreement. No calibration was applied to the database. Phase 4 is not accepted.

To close the gate, the project team must capture real, quality-controlled MQ-135 observations under a reviewed protocol; independently label low/high reference conditions; assign distinct session IDs; preserve reference evidence; run the fitter against development rows only; review response direction and session variability; validate the resulting candidate; and record an authorized approval before explicitly applying it. Held-out observations must remain untouched for later evaluation and must never feed the fit. The Phase 5 scoring software is now implemented, but operational activation and acceptance remain gated on this real evidence and approval.
