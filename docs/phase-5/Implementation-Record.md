# Phase 5 Implementation Record — Hygiene Fusion and Explanations

**Status:** Software implementation present; Phase 5 acceptance and operational activation remain pending approved Phase 4 site calibration and reviewed score bands.

**Date:** 1 December 2026

## Implementation

- Added `paper-fusion-v1` as a separate deterministic backend engine. The default remains `hygiene-v1`; no existing live scoring behavior is silently replaced.
- The fixed roadmap weights are 0.40 MQ-135 relative index, 0.30 BME680 gas resistance, 0.20 relative humidity and 0.10 temperature. MQ-3 and pressure are context only.
- The engine requires all four channels. It takes each channel's median from at least three observations within the freshness window (default 300 seconds). Only `live_hardware`, `valid`, correctly identified sensor readings with expected units are admitted. BME680 gas additionally requires `gas_valid=true` and `heater_stable=true`.
- Every channel requires distinct, finite, in-range clean and concern anchors, a source dataset SHA-256, the same approved facility calibration version and reviewer, and approved versioned score bands. The clean anchor maps to zero risk and the concern anchor to 100 risk; decreasing response (such as a lower BME680 gas resistance) is supported.
- Per-channel medians, coverage, normalized risks and weighted contributions are written to score explanations. Individual contributing `ScoreInput` records store weighted contributions and weights; stored decimal remainders are allocated so channel and total weights sum exactly to 1 at six-decimal database precision. Raw `SensorReading` values and quality are not rewritten.
- If any channel lacks required valid coverage, site calibration is missing or inconsistent, a BME gas heater is invalid, or score bands are absent, the result is unknown with no numeric hygiene score. Simulated readings never fill missing physical channels.
- Added `configure_fusion_calibration.py` to validate an approved four-channel record and optionally apply it transactionally to the registered sensors at its facility with audit entries. It was not run and no database calibration was changed.
- No database schema migration, API route or frontend design was added in Phase 5. Phase 6 alert-state behavior was implemented separately and is recorded in `docs/phase-6/Implementation-Record.md`.

## Files changed

- `backend/app/services/fusion_v1.py` — pure fusion algorithm and gates.
- `backend/app/services/scoring.py` — explicitly selected persistence path and channel evidence.
- `backend/app/api/washrooms.py` — scoped live score response includes grouped persisted channel weights, weighted contamination points, normalized risk and sample coverage.
- `backend/app/core/config.py`, `backend/.env.example` — engine selector; default `hygiene-v1`.
- `backend/scripts/configure_fusion_calibration.py` — validation and explicit, audited application of reviewed site calibration.
- `backend/tests/test_fusion_v1.py` — golden vector, weighting, median, freshness, missing/invalid/simulated and identity tests.
- `backend/tests/test_configure_fusion_calibration.py` — candidate validation regressions.
- `backend/tests/test_telemetry_ingestion.py` — persistence and contribution integration regression.
- `backend/tests/test_live_washrooms.py` — scoped API contribution response regression.
- `backend/.env.example` — documents the unchanged legacy default and explicit fusion selector.
- `docs/operations/Phase-5-Fusion.md` — configuration and operation notes.
- `docs/phase-0/phase-status-crosswalk.md` — active roadmap status.
- `docs/audits/IoTSense_Complete_Phase_Wise_Implementation_Plan.md` — current Phase 5 status.
- `docs/phase-4/Implementation-Record.md` — Phase 4 dependency wording.
- `docs/hardware/Phase-5-Progress.md`, `docs/operations/Integration-Phase-5.md` — labeled as historical old-roadmap records.
- `docs/phase-5/Implementation-Record.md` — this record.

## Verification

- Focused command: `python -m pytest tests/test_fusion_v1.py tests/test_configure_fusion_calibration.py tests/test_telemetry_ingestion.py tests/test_live_washrooms.py tests/test_rules_v1.py -q` — **40 passed, 9 subtests passed**.
- Full backend command: `python -m pytest -vv --tb=short -o faulthandler_timeout=10` — **77 passed, 1 skipped, 19 subtests passed**. The skip is the existing optional shared Redis integration.
- Ruff passed on the fusion engine, persistence/configuration logic, app configuration and their new tests. The touched legacy route/test files passed with existing FastAPI `B008` dependency-default and legacy `E501` line-length rules ignored.
- `git diff --check` passed.
- Existing `hygiene-v1` remains the default and its regression tests pass.
- Golden vectors use synthetic test fixtures only. They verify deterministic arithmetic and guards; they are not field measurements, evidence for sensor response direction, or approved score bands.
- No schema migration or calibration application was performed.

## Acceptance and activation remain pending

Phase 4 has no real independently labeled, approved site calibration. Phase 1 physical acceptance is also incomplete, including BME680 gas validation and physical sensor verification. The paper engine is therefore not selected by default and no paper-derived score is claimed. The new tests prove code behavior only. The browser interface is not updated in this phase; Phase 7 owns API-backed UI integration.

To activate at a verified site, first complete the Phase 1 and Phase 4 physical/evidence gates. Prepare a reviewed record with all four channels, exact registered sensor IDs, clean/concern anchors and source dataset SHA-256 values; validate without `--apply`; secure authorized approval; then apply it. Configure explicitly reviewed score bands and `HYGIENE_SCORE_ENGINE=paper-fusion-v1`, restart the backend, and confirm output and persisted inputs against the golden vectors and real accepted telemetry. Until then, keep the default engine and do not enter invented calibration values.
