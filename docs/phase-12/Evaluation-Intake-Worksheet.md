# Phase 12 Evaluation Intake Worksheet

**Do not use as an approved protocol.** Complete with the research owner and retain the approved, versioned copy outside public Git if it contains sensitive study details. The field evaluation remains blocked until required Phase 1/4–11 gates and data prerequisites pass.

## A. Study and approval

- Study/research question:
- Intended sites/washrooms and dates:
- Primary endpoint:
- Secondary endpoints:
- Protocol ID/version:
- Protocol file SHA-256:
- Approving owner and approval date:
- Institutional/privacy review reference (if applicable):
- Data retention and access rules:

## B. Reference labels

- Label rubric/version and allowed classes:
- Who performs inspections and qualification/training:
- Blinding procedure and how it will be verified:
- Label disagreement/adjudication rule:
- Sensor-observation to inspection matching window:
- Sensor-window aggregation rule:
- Treatment of independent operational cleaning confirmations versus research inspections:

## C. Frozen model register

Complete all rows before confirmatory collection/evaluation. List a source revision and immutable configuration/calibration digest. Do not call the historical demo score validated.

| Model | Exact algorithm and source revision | Inputs/quality gates | Calibration/threshold/config digest | Approved for comparison? |
|---|---|---|---|---|
| M1 | **Owner definition required** | | | |
| M2 | Historical browser comparator: 50/50 normalized MQ-135 and BME680 gas/VOC; conditional MQ-3 +10 prototype bonus. Confirm exact source/revision or exclude. | | | No validation claim |
| M3 | **Owner definition required** | | | |
| M4 | **Owner definition required** | | | |

## D. Data eligibility and split

- Eligible `source_mode` and sensor/device identities:
- Required sensor `quality` states and handling for invalid/missing/stale/warming-up/uncalibrated channels:
- Warm-up and stabilization exclusion rule:
- Duplicate/replay handling:
- Development vs held-out grouping unit:
- Held-out site/date boundary or deterministic grouping seed/rule:
- Person authorized to create and lock the split:
- Confirmation that held-out labels remain inaccessible during model/calibration/threshold selection:
- Minimum required sites, washroom-days, inspections, and per-class labels:
- Stopping rule:

Keep correlated readings and inspections from the same washroom-day within one split. Freeze and hash the manifest before accessing held-out labels. If the dataset cannot support a site-held-out design, state the limitation and have the owner approve an alternative before collection; do not change the split after seeing results.

## E. Analysis plan

- Primary metric and justification:
- Secondary metrics:
- Confidence interval method:
- Class imbalance and missing-prediction treatment:
- Multiple comparisons/subgroup analysis plan:
- Model-specific coverage reporting:
- Common-cohort comparison rule:
- Software/runtime version and code revision:
- Reproduction reviewer:

## F. Source dataset and artifacts

- Research export archive path/access-controlled location:
- Export `manifest.json` and CSV SHA-256:
- Protocol SHA-256:
- Held-out split manifest SHA-256:
- Firmware, calibration and algorithm version identifiers:
- Dataset collection window and timezone:
- Counts before exclusions and by every exclusion reason:
- Counts of matched labels and scored predictions by model/class:
- Reproducibility bundle location and review outcome:

Do not put raw personal data, private inspection notes, evidence references, credentials, or identifying images into a public repository. Do not fill any observed-result fields from sample/demo fixtures.

## Release decision

- [ ] All required Phase 1–11 dependencies are accepted or an approved, documented exception exists.
- [ ] Protocol and model register are approved and frozen.
- [ ] Real physical data provenance and independent label process are verified.
- [ ] Held-out assignment and digest were locked before label access.
- [ ] All denominators, exclusions, coverage and limitations are reported.
- [ ] Another reviewer reproduced source hashes and headline tables.
- [ ] Research owner approved handover.

Until all applicable items are checked, Phase 12 remains pending. A completed worksheet alone is not evidence of successful field evaluation.
