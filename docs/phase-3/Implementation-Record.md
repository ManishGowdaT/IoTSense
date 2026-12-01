# Phase 3 — ESP32 network ingestion

**Roadmap:** `docs/audits/IoTSense_Complete_Phase_Wise_Implementation_Plan.md`
**Software status:** Implementation added; acceptance pending
**As of:** 1 December 2026

## Implementation

- Added an optional ESP32 Wi-Fi client that posts directly to `POST /api/v1/telemetry` with the provisioned `X-Device-Key`.
- HTTPS is mandatory. The firmware validates a configured CA certificate and disables redirects; it has no insecure-TLS fallback. Wi-Fi credentials, API origin, device key and CA live in ignored `firmware/esp32/IoTSenseNetworkConfig.h`, based on `IoTSenseNetworkConfig.h.example`.
- SNTP establishes the UTC clock. Direct telemetry remains queued-disabled until time and the API's authenticated sequence baseline are available. USB sensor output continues while the network worker operates on a separate FreeRTOS task.
- Telemetry preserves the exact single MQ-135/MQ-3 raw ADC counts and actual BME680 fields/units. In-range MQ counts are labeled `uncalibrated` (rail readings `invalid`); they are not gas concentrations and cannot qualify as calibrated score inputs. Missing or non-valid BME values remain null with their quality state; no sample values are generated.
- A Preferences/NVS outbox stores up to eight request bodies and their assigned backend sequence numbers. Sequence state persists across reboots, queued requests are retried oldest-first with capped backoff, and records are removed only after HTTP 202. An ambiguous lost response safely retries the identical body, relying on the API's `(device, sequence, payload hash)` idempotency. A full queue refuses to overwrite older pending data and reports the condition over USB.
- The existing local USB gateway and its SQLite outbox are unchanged and remain an alternative path. Do not run both transport paths against one device at once; they allocate sequences independently.
- The API now accepts `value: null` for non-valid qualities (`missing`, `invalid`, `stale`, `warming_up`, `uncalibrated`) while still rejecting a null value marked `valid`. This lets direct firmware transmit sensor faults without substituting fake readings.

## Verification

- Frontend + firmware source-contract suite: **37 passed, 0 failed**.
- Backend suite: **50 passed, 1 skipped, 0 failed** (19 subtests). The optional Redis integration test is skipped because the Redis CI service is not configured.
- Existing USB gateway suite: **17 passed, 0 failed**.
- Ruff on the changed backend regression test: passed. `git diff --check`: passed.
- ESP32 compilation could not be completed in this environment. The available Arduino CLI reports `Platform 'esp32:esp32' is not found: platform not installed`; it attempted to download the Arduino library index and failed DNS resolution for `downloads.arduino.cc`. No ESP32 core was installed and no system configuration was changed. The earlier Phase 1 compile applies to the earlier USB-only firmware source and does not verify this Phase 3 firmware.
- No firmware was uploaded and no physical device/API request was made. Wi-Fi, TLS trust and the persisted outbox have only source-contract coverage.

## Configure and build on the hardware computer

1. Provision the ESP32 in IoTSense and retain the one-time device key securely. Confirm its expected sensor keys are `mq135`, `mq3`, and `bme680`.
2. Copy `firmware/esp32/IoTSenseNetworkConfig.h.example` to `firmware/esp32/IoTSenseNetworkConfig.h`. Fill in 2.4 GHz Wi-Fi credentials, the HTTPS **origin only** (no path, query, or trailing slash), the active device key, and the PEM CA that validates the API certificate. The example placeholders intentionally keep networking disabled. Never commit the real header.
3. Ensure the ESP32's Wi-Fi can reach the API hostname and SNTP on UDP/123. `localhost` is not usable as the API hostname from the ESP32. A LAN server must have a certificate trusted by the configured CA and must serve the API over HTTPS.
4. From the repository root, stage the named sketch folder and config header. This is generated under ignored `output/`:

   ```powershell
   $sketch = Join-Path (Get-Location) 'output\phase3-compile\IoTSenseLive'
   New-Item -ItemType Directory -Path $sketch -Force | Out-Null
   Copy-Item firmware\esp32\IoTSenseLive.ino (Join-Path $sketch 'IoTSenseLive.ino') -Force
   Copy-Item firmware\esp32\IoTSenseNetworkConfig.h (Join-Path $sketch 'IoTSenseNetworkConfig.h')
   & 'C:\Program Files\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe' compile --libraries 'C:\Arduino\libraries' --fqbn esp32:esp32:esp32 'C:\Users\Manish gowda\Downloads\IoTSense\output\phase3-compile\IoTSenseLive'
   ```

   This only compiles and does not upload. Existing Phase 1 library/core versions are listed in `../phase-1/Implementation-Record.md`. In Arduino IDE, the same named sketch folder can be opened, **ESP32 Dev Module** selected, and **Verify** chosen before any upload.
5. Open Serial Monitor at 115200 baud and look for Wi-Fi connection, synchronized clock, successful sequence baseline, then `[NETWORK] Telemetry sequence … acknowledged by API.` Check the persisted washroom history for the same sequence and exact MQ counts.

## Phase 3 acceptance checklist — still required

- Compile the actual current source for ESP32 Dev Module with the private config header; record source hash and compiler/core/library versions.
- Confirm TLS succeeds with the API's real certificate and rejects an untrusted certificate; ensure no key appears in Serial logs or requests to another host.
- Confirm an authenticated 202 creates exactly one accepted event with matching sensor keys, UTC observation/receipt timestamps, firmware version and exact raw MQ values. Retry the identical request and verify one stored event.
- Stop API connectivity while Wi-Fi/time remain available; observe the outbox retain ordered readings. Restore the API and verify each queued event is accepted exactly once. Reboot with queued records present and verify they survive and drain in order.
- Reboot after the queue is empty and verify the ESP32's next API sequence is greater than the previously accepted one. Confirm BME environmental readings remain available when gas is warming up/invalid.
- Fill the eight-entry queue in a controlled test and verify it does not overwrite pending records, reports full capacity, and resumes after acknowledgements.
- Observe behavior for records older than the backend's configured one-day replay window. The current backend rejects those as too old; the firmware intentionally retains them and requires operator review rather than deleting or retimestamping data.

**Acceptance gate:** Phase 3 is not accepted until compilation and the physical authenticated delivery, idempotency, reboot and outage/retry checks above pass. Do not mark source tests as physical evidence. No Phase 4 work is included.
