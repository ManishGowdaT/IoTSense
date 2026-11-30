# Phase 4 progress: authoritative evidence-aware score

## Implemented

- Connected `hygiene-v1` evaluation to physical telemetry ingestion inside the same database transaction as the event and sensor readings.
- Score inputs are restricted to the event's MQ-135 relative index. MQ raw ADC, MQ-3, BME680, sample/simulation records and unapproved calibration cannot generate a numeric result.
- For approved input, per-reading risk is `clamp((relative_index - baseline_index) / (attention_index - baseline_index) × 100, 0, 100)`; raw score is `100 - average risk`. Versioned cutoffs classify clean/moderate/dirty. The engine reports an environmental indicator, not cleanliness proof.
- Requires a versioned calibration with `baseline_index`, `attention_index` and an explicit approval record (`approval.status=approved`, `approved_by`, `approved_at`). Relative indices and anchors must be within 0–100, with attention above baseline.
- Requires explicitly configured and versioned score bands plus an approver before returning numeric classification. Until both gates pass, a `HygieneScore` row is persisted as `unknown` with an evidence quality and explanation.
- Persists exact MQ-135 reading links in `ScoreInput`; included inputs keep risk contribution and weight, while excluded MQ-135 inputs are linked with an exclusion reason. Score explanation records band configuration; linked input explanations snapshot the calibration version, anchors and approver.
- Includes score result, algorithm version, quality, source, calculation time and explanation in the live API and dashboard detail view.
- No schema migration was required; existing `HygieneScore`, `ScoreInput`, and sensor calibration metadata fields are reused. Duplicate telemetry does not create another score.

## Verification

- Backend unit/in-memory SQLite tests: 22 passed, including score boundaries, deterministic replay, missing/stale/invalid/unapproved inputs, sample isolation, numeric calibrated scoring, transactional persistence, exact MQ-135 input linkage, duplicate telemetry idempotency and duplicate-metric rejection.
- Frontend/firmware tests: 13 passed; production Vite build passed.

## Acceptance still pending

The checked-in settings intentionally leave score bands unset, and provisioned sensors have no approved calibration by default. Therefore the current installation will store/display `Unknown` until project calibration data and reviewed score bands are supplied. No thresholds were invented. Calibration experiments, academic review, configuration in a separate PostgreSQL development database, and a physical-device end-to-end check were not performed here. Phase 5 remains responsible for persisting and managing incidents from alert candidates; this increment does not create alerts.
