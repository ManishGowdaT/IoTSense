# Integration Phase 4 — approved scoring configuration

The integrated workspace uses persisted hygiene-v1 evaluations from the existing MQ-135 backend policy. Browser USB estimates remain labelled prototypes. The gas/VOC algorithm revision remains a separate policy decision.

## Apply reviewed calibration

Prepare a private JSON calibration record using experimental baseline_index and attention_index values in 0–100, attention above baseline, calibration_version and approval containing status approved, approved_by and a timezone-aware approved_at. Optional alert_index requires explicit alert_severity low, medium or high. Keep experiment evidence with the approval record.

Validate from the backend directory before any database write.

```powershell
./.venv/Scripts/python.exe -m scripts.configure_calibration ../secrets/reviewed-calibration.json
```

Confirm DATABASE_URL identifies the intended isolated database, select the registered MQ-135 sensor UUID, then explicitly apply.

```powershell
./.venv/Scripts/python.exe -m scripts.configure_calibration ../secrets/reviewed-calibration.json --sensor-id '<sensor UUID>' --apply
```

Application locks the selected sensor, records prior/new calibration in the audit log and leaves existing score evidence intact. Reapplying identical calibration is idempotent. This command is a local database-operator tool and requires existing database access.

## Score bands

Configure HYGIENE_SCORE_CLEAN_MIN, HYGIENE_SCORE_MODERATE_MIN, HYGIENE_SCORE_BANDS_VERSION and HYGIENE_SCORE_APPROVED_BY together in the backend environment using reviewed values, then restart the API. Missing approval/calibration/bands yields an unknown persisted evaluation with an explanation. The current isolated workspace runner inherits these settings from its launching terminal.

Only new events use changed configuration. Existing evaluations retain their algorithm/version/input evidence. MQ values remain unchanged during configuration. Full Phase 4 acceptance requires an approved calibration and policy record supplied by the project, followed by ingestion and agreement between persisted score, UI and exports.

## This increment

Added backend/scripts/configure_calibration.py and targeted validation regressions. Continued the existing backend policy as the default integration authority. No calibration or thresholds were applied to an operational sensor during this increment. Prior tests cover deterministic scoring, boundaries, evidence gating, transactional persistence and duplicate ingestion. Physical calibration acceptance remains open.
