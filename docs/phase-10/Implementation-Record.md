# Phase 10 Implementation Record

**Recorded:** 2 December 2026  
**Status:** Partial; deterministic preview improvements implemented, reliability acceptance remains pending.

## Implemented

- Extracted dashboard preview scenario behavior into `frontend/src/features/live/scenario.ts`. The preview fixture transforms are deterministic, use explicit room-name targets, and never mutate the base fixture rows.
- Fixed unreachable `Dirty` and `Device Offline` scenarios. Previously both targeted index 0, but the first washroom returned from the physical/live overlay before those scenarios could be applied. They now target `South Wing · Ground` and `West Lobby`; other scenarios target named sample rooms.
- `VITE_DATA_MODE=simulation` is isolated from physical serial input: the ESP32 connection control is disabled, `startSerial` has a defensive guard, and the BME demo-input control is unavailable in this mode. The banner identifies the selected scenario and says USB is disabled.
- The sample mode remains distinct from simulation mode and retains the existing optional USB-preview behavior. Physical USB measurements are not inserted into the persisted live workspace by this change.
- Existing freshness/reboot, invalid-gap, simulated-alert, gateway outbox, replay/idempotency, and durable queue contracts were reviewed; their tests remain in their owning frontend, firmware, gateway, and backend suites.
- Added `gateway/tests/test_fault_matrix.py`: a deterministic injected service-outage + ESP32-reboot + gateway-replay test using a temporary SQLite spool and a fake API. It exercises the real gateway sender/outbox code without opening network or serial connections.

## Verification

- Frontend/firmware tests: **45 passed, 0 failed** (`npm test -- --run`); includes 3 deterministic scenario/isolation regression tests.
- Frontend TypeScript check and production build: **passed** (`npm run build`).
- Gateway reliability/mapping tests: **18 passed** (`pytest gateway/tests` with repository root on `sys.path`), including the new outage/reboot/replay/recovery case.
- Backend suite from the previous Phase 9 verification: **92 passed, 1 skipped, 19 subtests passed**. No backend code changed in this Phase 10 increment.
- Firmware upload and service/device fault recovery were not physically run. Contract tests do not measure actual outage or restoration timing.

## Reliability evidence and remaining work

- Gateway tests verify durable ordered pending records, acknowledgement, monotonic sequence across process/device reboot, exact replay deduplication, changed-replay conflict, bounded queue behavior, and sequence synchronization.
- Deterministic fault-matrix result (`gateway/tests/test_fault_matrix.py`): API fails twice; retry waits recorded as 1s then 2s; after attempt 2, queued sequence 70 is still pending. A simulated device reboot during the outage contributes backend sequence 71. Replaying the original event returns its original sequence (70) without another queue entry; changed content for the same boot/sequence is rejected. On recovery, sender delivers `[70, 71]` in order and the queue drains to zero.
- Backend tests verify exact telemetry retry idempotency and conflicting retries. Firmware contract tests verify bounded persistent outbox ordering and retention after HTTP failure. Frontend serial tests verify duplicate/replay rejection, reboot boundaries, malformed frames, and stale evidence behavior.
- The 1s/2s waits above are retry-policy inputs recorded by a nonblocking fake clock; they are not elapsed recovery measurements. This deterministic software contract does not use a live API, PostgreSQL service, USB device, or ESP32.
- The seven UI scenarios are static sample previews; they do not synthesize a timed sensor stream or publish simulated telemetry. Sample `Recovery` is a preview label and is not an observed recovery measurement.
- No live operational score, cleaning verification, or incident may be derived from the deterministic preview scenarios. Simulated BME demo estimates remain a separate explicit browser-only comparator and are excluded from operational alerting.

## Acceptance still pending

1. Run a deterministic service/device fault matrix through a disposable API/database and record outage duration, queued count, replay count, duplicate/conflict responses, recovery time, and data gaps.
2. Confirm simulation mode in the running app cannot open a serial port; confirm sample mode and persisted live mode continue to behave as intended.
3. Verify hardware disconnect/reconnect and gateway/API outage recovery on the actual ESP32 and local stack. Do not infer physical reliability from contract tests.
4. Preserve Phase 9 database/API acceptance gates; Phase 10 does not apply migration 0007.

Phase 10 remains **partial** until the fault matrix and physical/service recovery checks are recorded.
