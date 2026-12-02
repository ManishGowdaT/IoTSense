# IoTSense Field Evaluation Protocol — Draft for Review

**State:** Draft only. Not frozen, approved, or executed.  
**Prepared:** 2 December 2026  
**Purpose:** Capture the decisions and evidence controls needed before a valid held-out evaluation can begin.

This draft is an implementation handover aid. It is not a research protocol approval, ethics determination, or report of measured results. Do not collect or analyze confirmatory field data under it until the responsible project/research owner approves and freezes the completed protocol.

## Current evidence boundary

- No approved field protocol execution, independently verified field labels, or eligible held-out dataset is currently recorded.
- Existing research exports identify record source and quality and carry protocol/blinding declarations. A declared blinding status is not proof that an inspector was actually blinded.
- The roadmap defines M2 as the historical browser comparator (50/50 normalized MQ-135 and BME680 gas/VOC inputs, with a conditional MQ-3 +10 prototype bonus). It does not define M1, M3, or M4, nor provide immutable versions/configurations for all four. M2 is experimental and is not a validated target.
- The paper-fusion backend remains gated on approved Phase 4 calibration and score bands. Do not present its outputs as a validated classifier before those gates pass.
- No result, accuracy, effect size, threshold, or sample-size claim is made here.

## Decisions required before protocol freeze

The owner must complete and approve each item below; unresolved values must not be guessed by the evaluator.

1. Research question, primary endpoint, secondary endpoints, and intended population of sites/washrooms.
2. Exact M1, M2, M3, and M4 definitions, source revision/hash, inputs, missing-channel behavior, thresholds, and configuration/calibration versions. State whether M2 is included despite its historical demo status.
3. Independent label rubric and who may assign labels; assessor training; how disagreements are resolved; inspection timing relative to sensor windows; blinding procedure and evidence.
4. Inclusion/exclusion rules for sensor quality, missingness, warm-up, calibration, stale readings, device identity, and unmatched inspections.
5. Observation-to-inspection matching window and aggregation rule.
6. Development/held-out split unit and date/site boundary. The split must be frozen before opening held-out labels; keep correlated records from the same washroom-day in one partition and prohibit fitting or threshold selection on held-out records.
7. Required site and date coverage, minimum denominators, and stopping rule. These are design decisions, not values to infer after inspecting results.
8. Primary metric, confidence interval method, per-class reporting, multiplicity handling, subgroup analyses, and handling of class imbalance.
9. Privacy, retention, access, and any institutional approvals applicable to the planned study.

## Proposed execution controls (for owner review)

1. Freeze protocol text and M1–M4 implementations/configuration hashes before confirmatory collection. Preserve the approved version and its SHA-256.
2. Capture physical telemetry with source, sensor/device identity, quality, observed/received timestamps, firmware version, calibration version, algorithm version, and immutable event IDs. Exclude simulation and demo/sample rows from field analyses.
3. Capture human inspections as separate labels. Record protocol version and blinded/unblinded procedure; never treat sensor-derived classifications as reference truth.
4. Assign whole washroom-day groups to development or held-out partitions using the approved rule. Save group IDs, assignment, source export digest, and split-generator version before evaluation. Do not tune any model or threshold from held-out labels.
5. Join eligible sensor windows to labels only under the frozen match rule. Report every exclusion reason and denominator from collected records through matched records to scored records, for each model and class.
6. Run each frozen model on the same eligible held-out groups where its required inputs are available. Report model-specific coverage as well as common-cohort comparisons; do not hide a model's unavailable predictions.
7. Produce a reproducible bundle containing protocol/version/hash, source export hash, split manifest/hash, model/config hashes, code revision, environment/dependency lock, inclusion/exclusion counts, per-model predictions, metrics, uncertainty method, limitations, and a human-readable report. Keep private inspector notes/evidence out of public exports.
8. Have the research owner review the bundle and independently reproduce its hashes and headline tables before handover.

## Proposed reporting table

For each M1–M4, report eligible labeled denominator; predicted denominator and coverage; confusion matrix; per-class precision/recall/F1 with the approved uncertainty method; macro-averaged metric if approved; missing/invalid/stale exclusions; and comparison cohort definition. Include site and time coverage. Do not rank models when their evaluation cohort or label availability differs without clearly reporting that difference.

## Freeze checklist

- [ ] Research owner approved protocol and privacy/ethics requirements.
- [ ] M1–M4 executable definitions and configurations are versioned and hashed.
- [ ] Reference label rubric, assessor process, blinding and disagreement handling are approved.
- [ ] Inclusion, matching, split, sample-size/coverage, endpoint and statistical analysis rules are fixed.
- [ ] Development/held-out assignment is saved and hashed before held-out labels are accessed.
- [ ] Real-data provenance and all required Phase 1/4–11 dependencies are accepted.
- [ ] Reproducibility environment and report artifacts are specified.

Until all freeze items and the roadmap's data prerequisites are satisfied, Phase 12 remains pending and no field evaluation result should be reported.
