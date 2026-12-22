# Phase 3 — Air-quality client implementation record

## Scope

Implemented an independent Open-Meteo Air Quality API client for modeled outdoor facility context. This does not expose a route, store observations, add a scheduler, join provider values to device telemetry, or affect hygiene scores. The Phase 4 acquisition service is responsible for independently applying the configured weather and air-quality refresh intervals.

## Changes

- Added `backend/app/services/air_quality_client.py` with a fixed HTTPS host, bounded response size, timeout, two-attempt network retry, redirect-host validation, and unit/timestamp validation.
- Modeled PM2.5, PM10, CO, NO2, SO2 and ozone concentrations are preserved in µg/m³. US AQI is preserved as an index, with its own `USAQI` unit. No conversions or inferred readings are performed.
- Missing and invalid individual fields remain explicitly `missing` or `invalid` with `value=None`. They are never replaced with sample data. Provider timestamp, retrieval time, provider interval, requested facility coordinates, grid coordinates, source and modeled-outdoor scope are retained.
- Added `AIR_QUALITY_REFRESH_SECONDS=900` as the independent cadence setting, separate from the weather client interval. Provisional coordinates and the opt-in setting are shared with the weather client.
- Added 13 focused tests for provenance, all seven metrics and units, missing/invalid values, malformed/oversized data, stale/future time, retry bounds, endpoint isolation, redirect rejection and opt-in behavior.

## Verification

- Focused test file: **13 tests passed**.
- Changed-file Ruff checks passed.
- Backend full suite: **118 passed, 2 skipped, 19 subtests passed**.
- The API client could not be smoke-tested against the live endpoint from the Python process because DNS is unavailable in the execution sandbox. Phase 0 recorded an earlier live provider response, but that does not verify this new client end-to-end.
- The official API documentation describes modeled pollutant concentrations in µg/m³, U.S. AQI as a distinct unit, and modeled spatial/temporal resolution. It also requires attribution to CAMS and Open-Meteo in user-facing use. Source: <https://open-meteo.com/en/docs/air-quality-api>.
- No UI, API route, database, firmware or hardware changes were made. No ESP32 connection or upload was attempted.

## Acceptance status

The client implementation and local contract tests are complete. Phase 3 acceptance remains **pending** a live smoke request through this client in a network-enabled local environment and later scheduling verification in Phase 4. External air-quality values are not evidence of indoor washroom conditions.

## Manual provider smoke test

From the backend directory in PowerShell:

```powershell
$env:EXTERNAL_WEATHER_ENABLED = "true"
try {
  .\.venv\Scripts\python.exe -c "from app.core.config import get_settings; from app.services.air_quality_client import fetch_configured_air_quality; print(fetch_configured_air_quality(get_settings()))"
} finally {
  Remove-Item Env:EXTERNAL_WEATHER_ENABLED -ErrorAction SilentlyContinue
}
```

Confirm all metrics report a value/unit or an explicit missing/invalid state, with current and retrieval timestamps and `modeled_outdoor_facility_context`. Do not assign any result to the BME680 or a washroom sensor.
