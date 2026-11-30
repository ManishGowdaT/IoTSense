# Phase 1 implementation record

**Date:** 30 November 2026  
**Roadmap:** `../audits/IoTSense_Complete_Phase_Wise_Implementation_Plan.md`  
**Status:** Firmware/frontend implementation completed. Automated frontend checks passed; ESP32 compilation could not launch the installed compiler in this Windows environment. **Physical hardware acceptance is pending.**

## Scope completed in this change

- Retained the roadmap's recorded pin map: ESP32 Dev Module; BME680 I2C `0x76`, SDA21/SCL22; MQ-135 AO to GPIO34; MQ-3 AO to GPIO35. This is copied from the user-provided/project-recorded configuration and is not a new physical inspection or wiring assumption.
- Changed USB firmware cadence to a 10-second schedule. MQ raw readings remain the exact single `analogRead()` counts; calibrated millivolts and 16-sample averages remain separate fields.
- Changed BME680 acquisition to Adafruit's `beginReading()`/`endReading()` asynchronous interface. The main loop services conversion/retry work without waiting for the BME conversion interval. `endReading()` runs only after its conversion deadline, when the installed Adafruit library reports no remaining wait.
- Preserved real BME680 temperature, humidity and pressure when valid independently of gas validity. Pressure is emitted in Pa; BME gas resistance is emitted in ohms and only when the gas-valid and heater-stable field bits are both set. Backwards-compatible hPa/kΩ fields remain in the USB record.
- Added newline-delimited telemetry identity and provenance: device and sensor IDs, firmware version, sequence, random per-boot ID, uptime, unsynchronized clock state, units and channel quality. BME values can be `valid`, `warming_up`, `missing` or `invalid`; the browser marks readings stale after 30 seconds. MQ raw ADC quality is distinct from its `uncalibrated` gas interpretation.
- Kept external Bengaluru weather separate from the ESP32 sensor cards. Weather is never substituted into the live BME values or scoring inputs.
- Kept simulation opt-in and labeled. A simulation-only comparison cannot create an operational alert. Physical scoring is unavailable while MQ calibration is unapproved; this change does not implement the roadmap's Phase 5 evaluator.
- Kept failed BME readings from stopping the MQ channel. BME recovery retries are rate-limited to 10 seconds and continue after a bounded group of attempts, allowing a reconnected sensor to be discovered.

## Changed files

- `firmware/esp32/IoTSenseLive.ino`
- `firmware/esp32/tests/firmware-contract.test.mjs`
- `frontend/src/features/live/serial.ts`
- `frontend/src/features/live/hygiene.ts`
- `frontend/src/features/live/LiveWorkspace.tsx`
- `frontend/src/App.tsx`
- `frontend/tests/live-serial.test.mjs`
- `frontend/tests/live-hygiene.test.mjs`
- `docs/audits/IoTSense_Complete_Phase_Wise_Implementation_Plan.md`
- `docs/hardware/Phase-1-Validation-Record.md`
- `docs/phase-0/Phase-0-Acceptance-Record.md`
- `docs/phase-1/Implementation-Record.md`
- `docs/phase-1/Hardware-Acceptance-Checklist.md`

No database schema, backend API, authentication or deployment files were changed. Phase 0 PostgreSQL migration/readiness/API smoke remains outstanding; historical migration evidence is not treated as current acceptance.

## Verification results

| Check | Result |
|---|---|
| Frontend + firmware source-contract tests | **34/34 passed** (`npm test`) |
| TypeScript + Vite production build | **Passed** (`npm run build`) |
| ESP32 Dev Module compile | **Blocked before compilation.** Arduino CLI found ESP32 core 3.3.12 and staged the sketch under the required `IoTSenseLive` folder, but Windows returned `Illegal System DLL Relocation` when launching `xtensa-esp32-elf-g++.exe`. The earlier CLI attempt was also rejected because the sketch folder name did not match the `.ino` filename. No toolchain/system changes were made. |
| Physical sensor/wiring acceptance | **Pending; not fabricated or inferred from code tests.** |

The source-level contracts, frontend tests and production build pass. Firmware compilation itself remains unverified because the installed compiler could not start; do not treat source tests as a successful ESP32 compile.

## Outstanding issues and risks

- No live board was opened or flashed during this implementation. Physical sensor data, ADC voltage safety, gas-heater stability, drift and reconnection behavior remain unverified.
- MQ raw counts are not ppm. The ADC voltage conversion must be compared with a meter, and divider resistor values/tolerances must be measured. No gas calibration or hygiene-score authority was introduced.
- The browser can classify a stale record only after its 30-second freshness window; it cannot detect a disconnected analog MQ sensor from plausible/floating ADC counts alone.
- Device clock is marked `unsynchronized`; the device sends uptime, not a UTC timestamp. Backend ingestion must assign receipt time in its future phase.
- Older serial records remain accepted where possible. Old formats cannot provide the full new quality/provenance contract.

## Acceptance gate

Phase 1 is **not accepted** until the ESP32 sketch compiles successfully and the user records every physical check in `Hardware-Acceptance-Checklist.md`, including 30 continuous records, measured divider safety, BME heater/gas validity, reboot identity and safe disconnect/reconnect behavior.
