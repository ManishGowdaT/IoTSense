# Phase 0 source-to-requirement traceability

This ledger maps the existing requirements ledger to the authoritative 13-phase roadmap. The roadmap describes target work; current code or a UI screen alone does not pass its exit gate.

| Requirement | Roadmap phase(s) | Main implementation evidence / gate |
|---|---|---|
| R-001 Multi-washroom dashboard | 7, 9 | Authenticated dashboard and room APIs; persisted data and freshness. |
| R-002 Product/admin screens | 7, 8, 9, 11 | Existing screen inventory reconciled to real API-backed workflows; no dead ends. |
| R-003 Live and simulation modes | 7, 10 | Separate source paths, labels, deterministic scenarios, no live fallback. |
| R-004 Authenticated device telemetry | 3 | Device-authenticated HTTPS delivery, validation, idempotency and database evidence. |
| R-005 Raw and derived separation | 2, 3, 5 | Immutable raw records and versioned derived inputs/results. |
| R-006 Hygiene score | 4, 5 | Approved calibration, paper-aligned evaluator and golden vectors. |
| R-007 Cautious cause explanation | 5 | Versioned channel evidence and quality-aware explanations. |
| R-008 Incident lifecycle | 6 | Persistent timed state, audit, deduplication, recovery and unavailable behavior. |
| R-009 Cleaning tasks/events | 8 | Authorized, audited task workflow and independent event record. |
| R-010 Before/after evidence | 8, 9 | Defined valid windows, independent confirmation and no cleanliness guarantee. |
| R-011 Four roles | 2, 7, 11 | Server authorization matrix and cross-tenant/role denial tests. |
| R-012 Device lifecycle/health | 2, 3, 7, 10 | Provisioning, credential lifecycle, freshness, diagnostics and recovery. |
| R-013 Analytics | 9 | Reconciled aggregates, time/source filters and explicit gaps/denominators. |
| R-014 Audit/system health | 2, 7, 11 | Scoped audit/admin views and release health/observability. |
| R-015 Responsive/accessibility | 7, 11 | Existing interface preserved; keyboard, focus, contrast and responsive acceptance. |
| R-016 Missing/stale/invalid/offline | 1, 3, 5, 6, 10 | Per-channel quality, unknown/unavailable states, fault and recovery tests. |
| R-017 MQ relative-only semantics | 1, 4, 5 | Source labels and characterization; no unsupported ppm claims. |
| R-018 BME680 support | 1, 4, 5 | Verified identity, stable measured channels and independent gas validity. |
| R-019 MQ-3-dependent behavior | 1, 4, 8 | Verify model/response direction; cleaning is not inferred solely from alcohol response. |
| R-020 Deployment/TLS/observability | 11 | Target environment, HTTPS, operations/backup/restore/rollback evidence. |
| R-021 Repeatable simulation | 10 | Isolated deterministic simulator cannot affect live scoring/alerts. |
| R-022 Operator/developer documentation | 0, 11, 12 | Current runbooks, release metadata, reproducibility and known limitations. |

## Contract and hardware reconciliation

- The reviewed runtime currently exposes 33 OpenAPI paths while `backend/openapi.yaml` contains 39. Exact method/path differences, including camelCase versus snake_case path parameter names and documented-but-absent routes, are in `route-inventory.json`. Update the contract alongside the owning API phase; do not assume a documented route exists.
- User-confirmed current sensor model is MQ-135, not MQ-137. User-confirmed current board mapping (MQ-135 GPIO34, MQ-3 GPIO35) wins over the paper's conceptual swapped pins and stale examples. BME680 is fixed at 0x76, SDA21/SCL22. Verify dividers electrically in Phase 1.
- Raw MQ ADC counts are exact source values. Calibrated millivolts, nominal voltage estimates and averaged values are distinct measurements/derivations and must not replace raw counts.
- Browser M2 is prototype-only. Backend `hygiene-v1` and the future paper-aligned fusion are separate algorithms. No change to thresholds or live scoring is authorized by this Phase 0 record.

