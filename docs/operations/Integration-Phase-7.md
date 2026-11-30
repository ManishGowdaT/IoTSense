# Integration Phase 7 — release verification

Verified 8 November 2026.

## Completed checks

- Frontend/firmware suite passed with 27 checks. TypeScript and Vite build passed.
- Gateway suite passed with 17 tests.
- Explicitly running all ten backend test modules passed with 43 tests and one skipped Redis integration check. The broad discovery run stalled locally and was interrupted. This remains a test-runner reliability issue to investigate in CI.
- Focused undefined-name/import checks and diff checks passed.
- Real PostgreSQL ingestion/outbox rehearsal passed again using the 33-frame capture, duplicate requests, 66 stored events, raw-count comparisons and revoked-key rejection.
- Added --verify-backup to tools/phase2_integration.py. A custom-format archive was listed and restored into a fresh uniquely named database in the isolated cluster. Schema revision and row counts matched for telemetry_events, sensor_readings, hygiene_scores and score_inputs. The archive SHA-256 and restored database name are recorded in Phase-2-Integration-Results.json.
- Private backup archive remains under ignored secrets/. The restored database is preserved in the isolated cluster. Temporary API and PostgreSQL runner services stop on exit.
- Session cleanup invalidates report generations so outstanding history/report responses cannot repopulate the next user's current workspace.

## Repeat the isolated database rehearsal

```powershell
./backend/.venv/Scripts/python.exe tools/phase2_integration.py --verify-backup
```

This command provisions a dedicated replay device on each run and creates a new restore database. It preserves prior test artifacts. Its target is the workspace-local PostgreSQL cluster on port 55432. The report describes captured physical values replayed with a current validation timestamp and explicit replay metadata.

## Outstanding acceptance

Full Phase 7 acceptance remains open for the new Phase 5/6 browser form and pagination/export controls, concurrent PostgreSQL transition requests, real Redis integration, dependency advisory audits, keyboard/contrast/mobile inspection and production TLS/proxy/observability/retention verification. Physical heater conversion and instrument checks remain deferred. Phase 4 also needs genuine approved calibration and score bands before an operational numeric score and sensor-triggered incident can be demonstrated.

Restore verification currently compares schema revision and core evidence row counts. It has not demonstrated point-in-time recovery, restored-user application access or every operational table. The archive contains local account data and must remain private.

## Release workflow

Run the integration launcher with backend/.venv/Scripts/python.exe tools/run_integrated_workspace.py and use http://127.0.0.1:4174/app/dashboard. Login credentials are local in secrets/phase2-integration.json. The separate gateway launcher requires an explicitly selected port and actual firmware version. Keep API/backend scoring as the persisted operational authority and use source labels for recorded captures. Use docs/deployment/Phase-7-Release-Runbook.md for deployment checks.

The current result supports a local recorded-data integration demonstration. Production release and complete physical acceptance require the outstanding gates above.
