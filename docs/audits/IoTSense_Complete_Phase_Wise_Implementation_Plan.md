# IoTSense complete phase-wise implementation roadmap

**Source:** user-supplied `IoTSense_Complete_Phase_Wise_Implementation_Plan.pdf`, 21 pages, dated 30 November 2026. This project copy records its decisions and delivery sequence for future work. The source PDF remains in the user's Downloads folder.

**Roadmap authority:** this 13-phase roadmap (00–12) supersedes the earlier project-specific 0–7 roadmap for future sequencing. Older plans and implementation records remain historical evidence; their phase numbers are not interchangeable with this plan's phase numbers.

## Project-wide decisions

- Retain React + Vite + TypeScript, FastAPI, SQLAlchemy, Alembic and PostgreSQL. Extend the existing product; do not rewrite its framework or redesign its interface as a prerequisite.
- The backend is the sole authority for live score and operational state. Browser prototype scoring may remain only as a clearly identified comparator/demo.
- Simulated readings never enter live scores, field results or operational alerts. Missing, invalid, stale, warming-up, uncalibrated and offline states stay explicit.
- MQ responses are relative unless gas-specific reference calibration supports stronger claims. MQ-135 is a broad gas-response sensor, not an ammonia-specific instrument. BME680 gas resistance is not ppm. Do not claim microbial detection, medical diagnosis or surface cleanliness.
- Separate observation, derived score, incident state, staff task, independently confirmed cleaning and environmental recovery.
- Working software is not evidence of sensor accuracy or research performance. Phase 12 requires actual independently labeled field data or must remain explicitly pending.
- Use isolated development data and secrets outside Git. No broker or cloud vendor is required by the initial architecture.

## Phase sequence and gates

| Phase | Workstream | Dependencies | Completion evidence |
|---:|---|---|---|
| 0 | Baseline and architecture | None | Frozen code reference; runtime, route and gap inventories; versioned contract and source traceability; score comparators separated; build, migration and API smoke evidence; no tracked secrets. |
| 1 | Hardware and firmware acquisition | 0 | Verified installed sensors/wiring; safe divider voltage; repeated quality-tagged measurements; reboot and disconnect/reconnect evidence. |
| 2 | Backend data and identity | 0; can overlap 1 | Clean migration and upgrade, scoped entities and provisioning, role/tenant tests, device key shown once and stored hashed. |
| 3 | ESP32 network ingestion | 1–2 | Physical ESP32 authenticated HTTPS delivery, durable raw event, idempotency, reboot/outage/retry evidence; no simulated live event. |
| 4 | Characterization and calibration | 1–3 | Labeled development observations, verified response direction, versioned site baseline, approval and reproducible fit; no field-label leakage. |
| 5 | Hygiene fusion and explanations | 2–4 | Paper-aligned validity-aware backend engine with golden vectors, coverage/freshness gates, channel contributions and reproducible versions. |
| 6 | Alert state machine | 5 | Persistent deterioration/recovery timing, unavailable transitions, deduplicated incidents and restart/concurrency tests. |
| 7 | Frontend integration | 2–3; score/alerts need 5–6 | Existing React screens use scoped authenticated APIs; no live fixtures; loading/error/stale states and role restrictions verified. |
| 8 | Cleaning operations | 5–7 | Audited assigned task and independent cleaning confirmation, recovery windows and ERI; MQ-3 alone never confirms cleaning. |
| 9 | History, analytics and research exports | 4–8 | Reconciled paginated history, visible gaps/source/denominators, independent inspections and privacy-scoped reproducible exports. |
| 10 | Simulator and reliability | 3, 5–9 | Deterministic isolated simulation; no mixed-source scores/alerts; recorded outage, replay and recovery behavior. |
| 11 | Testing, security and deployment | 0–10 | CI, migrations, end-to-end hardware workflow, authorization, TLS, backup/restore, rollback, monitoring and release runbook. |
| 12 | Field evaluation and handover | 4–11 | Frozen protocol and held-out evaluation from saved real data, comparisons M1–M4, denominators/limitations and reproducible artifacts; otherwise explicitly pending. |

## Target system

Physical sensors → ESP32 acquisition and authenticated HTTPS → FastAPI validation/idempotent ingestion → PostgreSQL raw events/readings → deterministic scoring and alert/recovery processing → organization-scoped REST → the existing React application. Research observations, calibration, inspections and evaluation manifests are traceable to versions and source data. USB remains a diagnostic/bench path; the durable network path is a later phase.

## Contract decisions to carry forward

- Store UTC timestamps and distinguish device observation time from server receipt/evaluation time.
- Preserve raw values and quality/source/provenance; never replace invalid or missing live channels with generated values.
- Current known project wiring is BME680 at 0x76 on SDA21/SCL22, MQ-135 AO to GPIO34 and MQ-3 AO to GPIO35 through the existing divider arrangement. This supersedes the conflicting paper/repository example pin order for this board. MQ-137 is not part of the currently confirmed installed inventory.
- Phase 1 USB validation firmware now schedules acquisition every 10 seconds. The loop triggers BME680 forced-mode conversions asynchronously and emits a record when the conversion finishes. The physical interval and sensor stability still require bench verification. Phase 3 network delivery remains a separate future workstream.
- The historical browser score M2 is the frozen 50/50 normalized MQ-135 and BME680 gas/VOC comparator, with a conditional MQ-3 +10 prototype bonus. It is experimental and not a field-validated target.
- `hygiene-v1` is a separate existing server evaluator: calibrated MQ-135 relative-index rule with explicit approved calibration and score bands. It is not M2 and is not the new paper-aligned four-channel fusion engine. Until characterization/calibration and reviewed bands exist, live score remains unknown.
- The paper-aligned Phase 5 engine uses fresh valid channel medians and approved site calibration, weights 0.40 MQ gas response, 0.30 BME680 gas resistance, 0.20 RH and 0.10 temperature; MQ-3 and pressure are context only. Its specified bands and 120-second incident state machine are future targets, not silently applied to current live data.

## Current project phase status at roadmap adoption

Phase 0 acceptance passed on 1 December 2026: the configured permanent PostgreSQL database was confirmed empty before migrations, upgraded through 0004, and passed Alembic schema parity; the separate disposable database also migrated cleanly. Permanent-database health/readiness and isolated PostgreSQL-backed login/session/scoped-read/logout smoke passed. See `docs/phase-0/Phase-0-Acceptance-Record.md`. Phase 1 firmware compiled for ESP32 Dev Module, but physical acceptance remains pending; see `docs/phase-1/Implementation-Record.md`. Phase 2 software acceptance passed with focused tenant/role/device-key tests; see `docs/phase-2/Implementation-Record.md`. As of 1 December 2026 the backend suite passes 50 tests with one optional Redis integration skip; frontend/firmware contract tests pass 37/37 and gateway tests pass 17/17. Phase 3 now includes direct ESP32 HTTPS, SNTP and a persistent retry queue in source, but acceptance remains pending a successful compile, provisioned HTTPS API configuration and physical delivery/outage/reboot verification; see `docs/phase-3/Implementation-Record.md`. Phase 4 adds a deterministic, development-only characterization and review-candidate workflow; it remains unaccepted until real, independently labeled site observations establish response direction and an authorized reviewer approves a site baseline. No calibration was applied. See `docs/phase-4/Implementation-Record.md`. Phase 5 now contains an isolated, versioned four-channel fusion engine, persistence and golden-vector tests, but its default remains `hygiene-v1` and there is no approved site calibration or score-band configuration to activate paper scores. See `docs/phase-5/Implementation-Record.md`. Phase 6 now contains persistent timed alert/recovery state, unavailable transitions and a periodic stale-state worker; PostgreSQL migration/concurrency and approved live-calibration verification remain open. See `docs/phase-6/Implementation-Record.md`. Phase 7 now defaults the React app to the authenticated persisted workspace and keeps sample/USB mode explicit; live multi-role session and ESP32-to-gateway acceptance remain pending. See `docs/phase-7/Implementation-Record.md`. The existing USB gateway remains available. Phase 8 now has audited independent cleaning confirmation/rework records and an ERI based only on subsequent valid physical classified-clean scores; migration 0006, live multi-role workflow and approved calibrated field-score verification remain open. See `docs/phase-8/Implementation-Record.md`. Phase 9 has source/quality-visible history and analytics, CSRF-protected protocol-linked human inspection records with private note/evidence fields excluded from list responses, and scoped reproducible research exports. The backend suite passes 92 tests with one optional skip; frontend/firmware contracts pass 42 and the production build passes. Acceptance remains pending applying PostgreSQL migration 0007, live role/workflow verification and protocol/privacy sign-off; inspection blinding is reported but not enforced. The immutable site/day evaluation split remains Phase 12 work. See `docs/phase-9/Implementation-Record.md` and `docs/phase-0/phase-status-crosswalk.md`. Phase 10 now has deterministic room-targeted preview scenarios and hard USB isolation in `VITE_DATA_MODE=simulation`; 45 frontend/firmware tests, 18 gateway tests and the production build pass. A fake-API fault matrix verifies two outage retries, sequence preservation across a simulated device reboot, ordered replay and queue drain. Live service/device outage and recovery measurements remain pending; see `docs/phase-10/Implementation-Record.md`.

