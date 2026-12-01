# Historical IoTSense Phase 5 Progress — Incidents and Cleaning Lifecycle

> Historical numbering from the earlier roadmap. The active roadmap is `docs/audits/IoTSense_Complete_Phase_Wise_Implementation_Plan.md`; its Phase 5 is Hygiene Fusion and Explanations. This document records earlier incident/cleaning work and is not the active Phase 5 acceptance record.

## Implemented

- Persist telemetry-derived incidents in the same transaction as the live observation and score evaluation.
- Create incidents only from the existing rule engine's calibrated, approved MQ-135 relative-index alert candidates; uncalibrated/raw-only sensor data cannot create incidents.
- Prevent simultaneous active alerts for a washroom and apply the configured alert cooldown. Add a unique nullable incident evidence key and PostgreSQL migration `0003_incident_deduplication`.
- Add tenant-scoped, paginated incident list and acknowledge/resolve endpoints. State changes add alert events and audit entries; invalid transitions return a conflict.
- Add tenant-scoped cleaning task create/list/detail/start/complete/cancel endpoints. Validate incident/washroom relationships and assignees, restrict staff to their assigned work, record every action, and audit mutations.
- Add the live workspace alert and cleaning-task panels. Administrators can create tasks and assign active maintenance staff; task completion is explicitly human-reported and is not sensor-verified.

## Validation

- Backend test suite: `26 passed` using SQLite in-memory fixtures.
- Ruff check: new operations API and migration checked clean after formatting; broad repository lint still includes existing findings outside Phase 5.
- Frontend: TypeScript and Vite production build passed.
- No PostgreSQL database was started or migrated during implementation. Apply migrations in deployment with the normal reviewed migration process.

## Operational dependency

Incident creation remains intentionally unavailable until the MQ-135 sensor has explicitly approved calibration metadata including `baseline_index`, `attention_index`, `alert_index`, `alert_severity`, and a version/approval record. This prevents fabricated or uncalibrated signals from opening operational alerts.
