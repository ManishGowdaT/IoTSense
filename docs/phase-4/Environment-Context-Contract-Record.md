# Phase 4 — Unified environment context contract

## Scope and behavior

Added an in-memory, versioned contract joining the two external provider states without combining their measurements. When `EXTERNAL_WEATHER_ENABLED=true`, the FastAPI lifespan starts two independent bounded poll loops. Weather uses `WEATHER_REFRESH_SECONDS` (300 seconds by default), and air quality uses `AIR_QUALITY_REFRESH_SECONDS` (900 seconds by default). Each request runs in a worker thread so network waits do not block API handling. With the option disabled, no external request is started.

The `environment-context-v1` snapshot contains separate weather and air-quality provider objects. Each has `valid`, `stale`, `missing` or `error` state, source, modeled-outdoor scope, observation and retrieval metadata, last-attempt and last-success times, and a non-sensitive error code. The latest successful provider observation is retained on failure. Its dynamic age is checked when a snapshot is read. One provider’s failure cannot overwrite or stop the other provider’s state.

The contract is attached to `app.state.environment_context` for future API integration. This phase adds no route, database schema, persistence or frontend changes. It does not place outdoor values into physical sensor records or hygiene scoring.

## Changed files

- `backend/app/services/environment_context.py`
- `backend/app/main.py`
- `backend/tests/test_environment_context.py`
- `backend/app/core/config.py`
- `backend/.env.example`
- `docs/phase-0/Hybrid-Environment-Implementation-Plan.md`

## Verification

- Focused contract tests: **6 passed**. They cover initial missing states, provider failure isolation, recovery, dynamic staleness, source/provenance separation and separate poll-loop intervals.
- Changed-file Ruff checks passed.
- Complete backend suite: **124 passed, 2 skipped, 19 subtests passed**.
- Live provider network behavior remains subject to Phase 2 and 3 smoke checks, which the current sandbox cannot perform due to DNS restrictions.
- No firmware upload or physical connection was performed.

## Acceptance status

The software contract and application-owned independent poll loops are implemented. Phase 4 code acceptance is subject to the recorded test and lint results. End-to-end observation exposure, persistence, tenant scoping and frontend presentation remain later-phase work.
