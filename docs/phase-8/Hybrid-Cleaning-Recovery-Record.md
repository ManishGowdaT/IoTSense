# Hybrid Phase 8 — Cleaning Detection and Recovery

**Status:** Software implementation complete. Operational acceptance remains pending database-backed live verification, approved calibration, and physical sensor checks.

**Date:** 22 December 2026

## Implemented

- Added a conservative MQ-135 response-trend assessment to each item returned by `GET /api/v1/cleaning/recovery`.
- A trend is assessed only for an independently confirmed cleaning and only from accepted `live_hardware` MQ-135 relative-index observations with valid quality, unit `1`, finite 0–100 values, and explicitly approved versioned calibration.
- Requires at least three observations within five minutes before and three within five minutes after the independent confirmation. It compares the medians and reports `decreasing`, `unchanged`, or `increasing`.
- Insufficient, missing, invalid, simulated, out-of-window, or unapproved data remains `unknown`. A `rework_required` inspection is `not_applicable`.
- The response explicitly says the trend is sensor evidence only, not proof of cleaning or cleanliness. It does not create a confirmation, change a score, resolve an alert, or affect ERI.
- Existing ERI behavior is preserved. ERI still requires independent confirmation followed by a later valid, physical, classified-clean backend score. Missing evidence remains unobserved.
- No external weather/AQ context, MQ-3 response, BME680 field, or simulated record is used as cleaning evidence. No schema or firmware changes were made.

## Files changed

- `backend/app/services/cleaning_response.py`
- `backend/app/api/operations.py`
- `backend/tests/test_cleaning_response.py`
- `backend/tests/test_operations.py`
- `docs/phase-8/Hybrid-Cleaning-Recovery-Record.md`
- `docs/phase-0/Hybrid-Environment-Implementation-Plan.md`

The existing `docs/phase-8/Implementation-Record.md` remains as historical evidence for the previous roadmap’s independent-inspection and ERI implementation.

## Verification

- Focused trend and cleaning operations tests: **13 passed**.
- Full backend suite: **149 passed, 2 skipped, 19 subtests passed**.
- Ruff checks on the changed service, API module, and tests: **passed**.
- No live PostgreSQL operation, authenticated browser check, provider request, firmware upload, or physical sensor test was performed.

## Acceptance remaining

- Apply and verify the existing migration chain in the configured database before live API validation. Phase 8 adds no migration.
- Verify that live post-confirmation records produce the correct trend only after the required samples arrive, and that trend output remains separate from independent confirmation and ERI.
- Approve and verify actual MQ-135 site calibration. No calibration values were invented.
- Verify real physical disconnect/reconnect and cleaning-response behavior. Physical acceptance remains pending.
