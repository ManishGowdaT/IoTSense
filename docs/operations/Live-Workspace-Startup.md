# Live workspace startup

Run from the repository root using PowerShell. The existing isolated PostgreSQL cluster and saved workspace credentials are required.

```powershell
$env:EXTERNAL_WEATHER_ENABLED = "true"
$env:EXTERNAL_ENVIRONMENT_FACILITY_ID = "65a35cd1-557e-4241-b53c-d0c5b877b6a9"
.\backend\.venv\Scripts\python.exe tools/run_integrated_workspace.py
```

The facility ID above is for the existing North Wing integration workspace. Use the configured facility ID for another installation.

In a second terminal, run the USB gateway:

```powershell
.\backend\.venv\Scripts\python.exe tools/run_integrated_gateway.py --port COM13 --firmware-version unknown
```

Open http://127.0.0.1:4174/app/dashboard. Login credentials are stored locally in the ignored secrets/phase2-integration.json file.

The launcher checks API and frontend ports before starting the database. If the existing workspace responds to readiness, frontend and authenticated device-sequence requests, it returns the existing dashboard URL. Other port conflicts are reported before launching additional services. On fresh startup, migrations run before the API starts, and both web services must respond before the ready message appears. A child process exit identifies the failed service and its exit code. Press Ctrl+C to stop services owned by that launcher.

## Phase 1 verification

- Existing workspace reuse verified on the running local instance.
- Three targeted startup tests passed.
- Fresh startup with the revised launcher and a deliberate service outage remain pending live verification. The existing gateway already supports serial and HTTP retry with durable queue storage.
