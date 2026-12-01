# Integration Phase 4 — approved scoring configuration

The integrated workspace uses persisted hygiene-v1 evaluations from the existing MQ-135 backend policy. Browser USB estimates remain labelled prototypes. The gas/VOC algorithm revision remains a separate policy decision.

## Characterize from labeled development evidence

The project-specific fitter accepts one registered MQ-135 at one facility per run. It uses only `live_hardware` `relative_index` observations labeled independently as `control_low` or `control_high`, with `quality=valid` or `uncalibrated` and `split=development`. It rejects simulated, missing, invalid, stale, warming-up and held-out rows. At least three independent sessions per condition are required. The observed direction must be increasing because that is the direction supported by the current MQ-135 scoring policy; a reversed or tied response produces no candidate.

The CSV must include these columns exactly (extra columns are allowed):

```text
observation_id,observed_at,site_id,sensor_id,sensor_key,metric,value,unit,quality,source_mode,split,session_id,independent_label,reference_labeler_id,dataset_version,protocol_id
```

`site_id` and `sensor_id` are registered UUIDs; `observed_at` is timezone-aware ISO-8601. Keep the source evidence and protocol version in the project's access-controlled research storage. Do not put identifiable or confidential observations in Git. Create the candidate in a new, non-existing output file:

```powershell
Set-Location C:\Users\Manish\Downloads\IoTSense\backend
./.venv/Scripts/python.exe -m scripts.characterize_calibration `
  ..\secrets\phase4-development-observations.csv `
  --output ..\secrets\phase4-candidate.json
```

The command records the exact input SHA-256, per-condition session and observation counts, labeler counts, session-median dispersion and a deterministic calibration version. The result is always `pending_review`; fitting does not approve or apply values. The CSV hash identifies the exact file but is not a substitute for an auditable source dataset or independent labels.

Review the protocol, source records, sensor/facility identity, response direction, dispersion and proposed anchors. An authorized reviewer must then record approval in the candidate's approval object (`status=approved`, reviewer identity and timezone-aware approval time) and retain the signed review evidence. Validate the reviewed file first using the existing command below. Its provenance binds the candidate to the original sensor and facility, so approval cannot move it to another sensor/site. Only after independent review and explicit operator authorization should the documented `--apply` command be used. Do not approve an example or unit-test fixture.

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
