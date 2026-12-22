# Phase 2 — Weather client implementation record

## Scope

Implemented the backend weather-provider client for the hybrid environment plan. This phase only adds a bounded, validated Open-Meteo weather retrieval path. It does not expose a new API, schedule background polling, persist readings, or connect weather values to ESP32 telemetry or hygiene scoring. Those responsibilities remain in later roadmap phases.

## Changes

- Added `backend/app/services/weather_client.py` with a fixed HTTPS provider endpoint, 8-second configurable timeout, at most two attempts, a 16 KiB response limit, final-host validation, and structured provider errors.
- Validated Open-Meteo current temperature, relative humidity, surface pressure, units, interval, coordinates and Unix timestamp. Staleness is bounded by the provider interval, with a 15-minute minimum allowance.
- Kept both requested facility coordinates and provider-grid coordinates alongside retrieval time and provider observation time. Every observation is labeled `open_meteo_weather` and `modeled_outdoor_facility_context`.
- Added opt-in weather settings with provisional Bengaluru coordinates to `backend/app/core/config.py` and documented them in `backend/.env.example`. The configured helper makes no request when the setting is disabled.
- Added 12 focused regression tests covering valid UTC values, units, invalid/missing/out-of-range values, malformed and oversized responses, stale/future timestamps, fixed endpoint, bounded retry, invalid options, opt-in behavior and redirect-host rejection.

## Verification

- Focused tests are included in the backend suite. The final full-suite run completed with **105 passed, 2 skipped, 19 subtests passed**.
- Ruff checks passed for the changed configuration, client and focused test files. A repo-wide Ruff invocation reports 171 findings in unrelated existing files, so no broad formatting changes were made.
- A fresh live fetch from the Python process could not run because DNS resolution is unavailable in the execution sandbox (`getaddrinfo failed`). The prior Phase 0 endpoint probe recorded a genuine Open-Meteo response, but that does not verify this new client end-to-end. Retry the client smoke test in a network-enabled local environment.
- No frontend build or firmware upload was performed. No ESP32 was connected. Physical checks remain deferred until the user reconnects hardware after the software phases.

## Acceptance status

Weather client implementation and software checks are complete. Phase 2 acceptance remains **pending** a fresh provider smoke test through this client from a network-enabled local environment. Scheduled acquisition integration belongs to Phase 4. No provider value has been represented as a BME680 measurement or used as local hygiene evidence.

## Manual provider smoke test

From `backend` in PowerShell, enable the source only for the current command and invoke the client:

```powershell
$env:EXTERNAL_WEATHER_ENABLED = "true"
try {
  .\.venv\Scripts\python.exe -c "from app.core.config import get_settings; from app.services.weather_client import fetch_configured_weather; print(fetch_configured_weather(get_settings()))"
} finally {
  Remove-Item Env:EXTERNAL_WEATHER_ENABLED -ErrorAction SilentlyContinue
}
```

The printed record must include UTC provider/retrieval timestamps, finite weather values, hPa pressure, provider interval, provider grid coordinates, and the outdoor-context source label. Do not copy the record into device telemetry.
