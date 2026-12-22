# Phase 2 — Live MQ-135 calibration workflow

The existing hygiene-v1 algorithm requires a reviewed MQ-135 calibration. The capture tool collects persisted physical relative-index observations during a labeled reference session. It uses the registered device, sensor and facility identities and excludes invalid, missing, simulated and rejected events. It writes a new development CSV without changing stored readings.

## Capture reference sessions

Keep the workspace and gateway running. From the repository root, configure the same isolated database for the calibration tools:

```powershell
$config = Get-Content secrets/phase2-integration.json -Raw | ConvertFrom-Json
$env:DATABASE_URL = "postgresql+psycopg://phase2_operator:$($config.database_password)@127.0.0.1:55432/iotsense_phase2"
$env:APP_ENV = "test"
Set-Location backend
.\.venv\Scripts\python.exe -m scripts.capture_calibration --device-id $config.device_id --condition control_low --labeler "observer-1" --protocol "site-protocol-v1" --dataset-version "site-dev-v1" --seconds 60 --output ../secrets/calibration/low-1.csv
```

Use the command only during an independently assessed, stable reference condition. The observer and protocol identifiers must describe the actual approved procedure. Repeat with unique output names for three independently observed low-response sessions and three high-response sessions, using `--condition control_high` for the latter. Do not deliberately create unsafe exposure. MQ-3 remains a response indicator and does not establish cleaning or contamination.

Combine the six CSVs after reviewing their labels and session identities:

```powershell
$files = Get-ChildItem ../secrets/calibration -Filter "*.csv" | Where-Object { $_.Name -ne "development.csv" }
$files | ForEach-Object { Import-Csv $_.FullName } | Export-Csv ../secrets/calibration/development.csv -NoTypeInformation
.\.venv\Scripts\python.exe -m scripts.characterize_calibration ../secrets/calibration/development.csv --output ../secrets/calibration/candidate.json
```

Review the candidate anchors, independent observations, response direction and spread. The existing configure_calibration tool validates and applies explicitly approved metadata to the selected sensor. Score classification also requires approved score bands. Phase 3 will integrate the approved score behavior into the live presentation.

## Verification

The read-only query found 59 eligible genuine MQ-135 readings in the active isolated database on 22 December 2026. The latest three relative indices were 54.68, 55.21 and 54.16. No independent reference labels were assigned, and no calibration or approval was applied. Physical reference capture and candidate review remain pending.
