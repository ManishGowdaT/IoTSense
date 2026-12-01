# Phase 1 implementation record

**Date:** 30 November 2026  
**Roadmap:** `../audits/IoTSense_Complete_Phase_Wise_Implementation_Plan.md`  
**Status (updated 1 December 2026):** Firmware/frontend software checks and ESP32 Dev Module compilation passed. **Physical hardware acceptance is pending.**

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

## Acceptance rerun — 30 November 2026

| Check | Result |
|---|---|
| Frontend + firmware source-contract suite | **34/34 passed**, 0 skipped (`npm test`) |
| TypeScript + Vite production build | **Passed** (`npm run build`) |
| Firmware/parser contract review | **Passed at source/test level:** firmware emits structured BME680 environment values in °C/%/Pa and gas resistance in ohms; the browser parser validates units and retains valid environment fields when gas quality is invalid/warming up. Regression tests confirm simulated values remain explicitly marked and the physical USB path does not invoke the demo substitution helper. |
| ESP32 package integrity | **Verified:** Arduino CLI 1.5.1, `esp32:esp32` 3.3.12, tool `esp-x32` 2601. Installed `xtensa-esp32-elf-g++.exe` SHA-256 `ac8d55c45dbcaefe082299357245d7f12786c61a4e3c06a8e21f31d6890fb29e`; the matching cached archive SHA-256 `82cbe0353c2e7c96acc8755c854aaa2d93d346c6a378fc692e60b3912c560108` matches the checksum in the local ESP32 package index. The compiler entry inside the archive matches the installed executable hash and size. |
| ESP32 compiler launch/firmware compile | **Blocked before compilation:** direct `--version` launch and Arduino CLI compile return Windows `Illegal System DLL Relocation` (system DLL occupied an address range reserved for Windows system DLLs). This persists with the verified executable, so a corrupt/incomplete Arduino package is not indicated. No Windows DLL, registry, or security settings were changed. |
| Physical acceptance | **Pending:** no genuine board acquisition, voltage measurement, heater observation, or disconnect/reconnect test was performed here. |

### Reproducible compile command

The command below was run successfully in authorized local execution on 1 December 2026 using the existing verified installation. It compiles only and does not upload:

```powershell
Set-Location 'C:\Users\Manish gowda\Downloads\IoTSense'
$cli = 'C:\Program Files\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe'
$sketch = Join-Path (Get-Location) 'output\phase1-compile\IoTSenseLive'
$sourceHash = (Get-FileHash 'firmware\esp32\IoTSenseLive.ino' -Algorithm SHA256).Hash
$stagedHash = (Get-FileHash (Join-Path $sketch 'IoTSenseLive.ino') -Algorithm SHA256).Hash
if ($sourceHash -ne $stagedHash) { throw 'Staged sketch differs from firmware source; copy the current .ino into the matching sketch folder first.' }
& $cli compile --libraries 'C:\Arduino\libraries' --fqbn esp32:esp32:esp32 $sketch
if ($LASTEXITCODE -ne 0) { throw "ESP32 compile failed with exit code $LASTEXITCODE" }
```

The earlier sandbox launch reported `Illegal System DLL Relocation`; the compiler launched in authorized local execution, indicating that the prior launch failure was confined to that execution context. Compilation then found a duplicate global declaration of `bmeConversionDeadline`. Removing the duplicate allowed the unchanged acquisition logic to compile. The staged source SHA-256 was `A3E4678C06CC480BC07BE6E14AF4C68E2D498EC0A4108D2402F2A916B3DF25A4`. ESP32 core 3.3.12 and Adafruit BME680 2.0.6 / Unified Sensor 1.1.15 / BusIO 1.17.4 were used. Result: **322,776 bytes (24%) program storage; 23,988 bytes (7%) global variables**. No system DLL, registry, security settings, Arduino core or libraries were changed.

The complete software acceptance checks were rerun: 34/34 tests passed and `npm run build` passed. These results validate browser/firmware source contracts but do not prove that the firmware compiles or that the sensors work physically.

## Outstanding issues and risks

- No live board was opened or flashed during this implementation. Physical sensor data, ADC voltage safety, gas-heater stability, drift and reconnection behavior remain unverified.
- MQ raw counts are not ppm. The ADC voltage conversion must be compared with a meter, and divider resistor values/tolerances must be measured. No gas calibration or hygiene-score authority was introduced.
- The browser can classify a stale record only after its 30-second freshness window; it cannot detect a disconnected analog MQ sensor from plausible/floating ADC counts alone.
- Device clock is marked `unsynchronized`; the device sends uptime, not a UTC timestamp. Backend ingestion must assign receipt time in its future phase.
- Older serial records remain accepted where possible. Old formats cannot provide the full new quality/provenance contract.

## Follow-up acceptance — 1 December 2026

- Targeted source fixes in this acceptance: removed the duplicate `bmeConversionDeadline` declaration in `firmware/esp32/IoTSenseLive.ino`; aligned the two authentication token unique-constraint names in `backend/app/models/entities.py` with migration 0002. No API, schema migration or unrelated frontend changes were made.
- Firmware compile: **passed** for `esp32:esp32:esp32`; see compiler version, source hash and memory use above.
- Firmware/frontend contracts: **34/34 passed**. Tests cover exact MQ raw values, structured BME units/validity, environmental readings preserved when gas is invalid, simulation isolation, serial framing and reboot identity.
- Frontend production build: **passed** with live data mode; TypeScript check passed.
- Read-only Arduino CLI discovery reported **No boards found**. No COM port was identified, no firmware was uploaded, and no physical readings were fabricated.

**Phase 1 verdict: CONDITIONAL PASS (software).** Compilation and software checks pass. Full Phase 1 acceptance remains pending the physical checklist, including sensor identity, ADC divider voltage safety, 30 consecutive 10-second records, BME gas/heater validity, MQ warm-up/drift, reboot identity, and sensor disconnect/reconnect. Do not treat a successful compile as physical hardware evidence.
