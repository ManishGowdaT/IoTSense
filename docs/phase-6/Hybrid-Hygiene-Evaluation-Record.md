# Hybrid Plan Phase 6 — Hygiene evaluation safeguards

## Scope and decisions

The active hybrid roadmap calls for local, versioned MQ rules, approved calibration anchors and score bands. The existing `hygiene-v1` scorer already implements that conservative behavior using fresh physical MQ-135 relative-index evidence only. It requires explicit sensor calibration approval/version/anchors and explicit, versioned score bands. No external weather/AQ values, MQ-3 values, raw ADC counts or simulated observations are accepted as score inputs.

This phase preserves that algorithm and its version for historical consistency. The optional `paper-fusion-v1` remains a separate BME680-based evaluator for genuine physical observations. External weather or air quality is not mapped to BME680 sensors and cannot satisfy its channel-coverage gate.

## Changes

- Added a pre-validation guard rejecting boolean telemetry values before Pydantic can coerce `true` or `false` into numeric sensor readings.
- Hardened the scoring rule itself to reject booleans and non-numeric runtime values, including direct in-process calls that bypass request validation.
- Added regressions for boolean input rejection and for scoring while external temperature/AQI records exist. The hygiene score remains linked only to the calibrated MQ-135 sensor reading.
- No calibration values, alert thresholds or score bands were added. No live BME680 or external observation is claimed as score evidence.

## Verification

- Focused rule and telemetry tests: **17 passed, 9 subtests passed**.
- Changed-file Ruff checks passed with the repository's existing `B008` and `E501` exceptions applied to the legacy telemetry/rule modules.
- Full backend suite: **136 passed, 2 skipped, 19 subtests passed**.
- No database migration, provider call, frontend build, firmware upload or physical acceptance was performed in this phase.

## Score availability and acceptance

The current local `.env` selects `hygiene-v1` and does not configure reviewed score bands. Therefore a numeric score remains intentionally unavailable unless the actual MQ-135 sensor has an explicitly approved site calibration and the organization has explicitly versioned/approved score bands. No example values should be copied into production calibration. A physical calibration study and approval remain outside code-level acceptance.

Phase 6 software safeguards are implemented. Numerical hygiene-score acceptance remains **pending approved site calibration and score bands**. This score is a sensor indicator, not proof of cleanliness or pathogen absence.
