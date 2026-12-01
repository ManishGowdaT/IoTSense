# Phase 1 Hardware Validation Record

**Status:** Historical record, superseded for current Phase 1 implementation by `../phase-1/Implementation-Record.md` and `../phase-1/Hardware-Acceptance-Checklist.md`. Its earlier successful compile and 2-second sampling statements refer to an earlier firmware revision only. The current firmware compile attempt was blocked before compilation by the installed Windows ESP32 compiler reporting `Illegal System DLL Relocation`; no system-level changes were made. Physical validation remains pending.

**1 December 2026 follow-up:** The current firmware subsequently compiled successfully for ESP32 Dev Module using the verified installed core/toolchain. The duplicate `bmeConversionDeadline` declaration was removed. See `../phase-1/Implementation-Record.md` for the exact source hash and memory use. No board was detected by read-only Arduino CLI discovery, and physical validation remains pending; the earlier blocked compile statement above records the prior attempt only.

## Bench configuration recorded from the project

| Part | Configuration |
|---|---|
| Board | ESP32 Dev Module |
| BME680 | I2C, fixed address `0x76`, SDA GPIO21, SCL GPIO22 |
| MQ-135 | AO through the documented voltage divider to GPIO34; 12-bit ADC; ADC_11db |
| MQ-3 | AO through the documented voltage divider to GPIO35; 12-bit ADC; ADC_11db |
| Sampling | Earlier firmware revision: USB Serial at 115200 baud; nominal 2-second interval. Current target: 10 seconds; see the Phase 1 implementation record. |

Do not connect either MQ analog output directly to an ESP32 ADC input. Confirm actual resistor values against the wiring before interpreting the derived voltage. ADC values remain relative readings, not ppm.

## Firmware changes

- BME initialization/configuration is retried at most three times, ten seconds apart. MQ readings and JSON telemetry continue during BME failures.
- Temperature, humidity and pressure are checked against broad physical limits before being accepted as a complete BME sample.
- Gas resistance is accepted only when nonzero and both BME680 field status bits are set: gas measurement valid and heater stable. The field status is read from gas ADC low-byte register `0x2B` (field base `0x1D` plus 14); bit masks are `0x20` and `0x10`.
- Each telemetry event includes a random boot ID, sequence, uptime, and BME gas/heater quality fields. The website can distinguish a board reboot from a repeated sequence in future ingestion work.
- Existing readable Serial Monitor output, raw ADC counts, sample interval and BME oversampling/heater settings are retained.

The installed Adafruit BME680 2.0.6 `performReading()` implementation assigns gas resistance when either the gas-valid or heater-stable bit is set (bitwise OR). This firmware independently requires both status bits before reporting a gas-resistance value. See the [Adafruit 2.0.6 source](https://github.com/adafruit/Adafruit_BME680/blob/2.0.6/Adafruit_BME680.cpp) and [Bosch BME68x status masks](https://github.com/boschsensortec/BME68x_SensorAPI/blob/master/bme68x_defs.h).

## Historical build evidence (before the 2 November review fixes)

The current `firmware/esp32/IoTSenseLive.ino` compiled successfully for `esp32:esp32:esp32` using ESP32 core 3.3.12 and Adafruit BME680 2.0.6, Unified Sensor 1.1.15, and BusIO 1.17.4.

- Program storage: 320,940 bytes of 1,310,720 bytes.
- Global variables: 23,860 bytes of 327,680 bytes.
- Compiler result: pass.

The Arduino CLI used temporary copies of the installed libraries because the sketchbook path contains non-ASCII characters. The first clean archive attempt encountered a transient Windows `ar.exe` copy error; an incremental retry completed successfully. No Arduino libraries or board packages were installed or changed.
## Physical acceptance checklist — still pending

Record actual results from the attached board; source compilation is not hardware evidence.

| Check | Result |
|---|---|
| BME680 chip ID `0x61` found at `0x76` | Pending |
| Startup configuration succeeds and reports fixed `0x76` | Pending |
| At least 30 consecutive records at the expected interval | Pending |
| Raw MQ values match the same JSON record exactly | Pending |
| BME gas-valid and heater-stable flags are both set before gas is emitted | Pending |
| Disconnect/reconnect and BME failure leave MQ output running | Pending |
| Board restart changes `boot_id` and restarts sequence safely | Pending |
| Resistor divider values and output voltage verified with a meter | Pending |

A valid gas resistance is not a ppm value or a hygiene certification. MQ relative indices remain uncalibrated.

## 2 November review corrections

Gas quality now reads 0x2B rather than the measurement-status byte. Offline samples preserve retry counts and deadlines instead of resetting them every two seconds. Frontend/firmware contract tests and frontend build pass; the revised sketch has not been compiled or exercised on hardware in this review.

## Approved Phase 0–1 implementation — 2 November 2026

The firmware preserves GPIO34 MQ-135, GPIO35 MQ-3, fixed BME address 0x76, oversampling, filter, 320 C / 150 ms heater, 115200 baud and nominal two-second sampling. No upload or physical acceptance was performed.

### Driver consistency and diagnostics

Reviewed installed `C:/Arduino/libraries/Adafruit_BME680_Library` version 2.0.6 and its bundled Bosch driver. `performReading()` invokes forced mode through `beginReading()` and waits for calculated conversion plus heater duration in `endReading()`; the installed wrapper doubles the remaining wait. The Bosch driver checks new data. Additional firmware diagnostics record elapsed conversion time and measurement index, reject an unchanged index or an active measurement, and preserve environmental readings independently of gas validity.

The low-gas BME680 uses gas quality byte 0x2B, with gas-valid 0x20 and heater-stable 0x10. Configuration readback checks chip 0x61, variant 0, humidity/temperature/pressure oversampling, filter and heater run state; heater resistance and wait register bytes are printed. A high-gas variant is rejected explicitly rather than interpreting its flags using the low-gas register. Readback does not independently prove heater plate temperature or compensation accuracy.

Offline cycles preserve retry state. Failed initialization is attempted at most three times, ten seconds apart; after exhaustion, reset the board to retry. A new measurement failure starts a bounded recovery series. I2C calls have a 100 ms timeout. MQ sampling and canonical JSON continue during BME failure. The JSON marker is emitted on startup, and each sample retains the existing canonical text header.

Boot identity now contains four random 32-bit words. This is a session identifier, not a security token; physical reboot testing remains required. The browser consumes boot identity, rejects same-boot repeated sequences and recently retired boot replays, and resets trends on a new boot.

### ADC measurement meanings

- `mq135_raw` / `mq3_raw`: original single `analogRead()` counts, unchanged and used for the original relative index.
- Existing pin voltage: nominal raw-count / 4095 * 3.3 estimate, retained for compatibility.
- `mq135_adc_mv` / `mq3_adc_mv`: separate `analogReadMilliVolts()` conversions using ESP32 core calibration support. They are not simultaneous with the raw-count conversion and still require meter comparison.
- `mq135_average_raw` / `mq3_average_raw`: arithmetic means of 16 further raw conversions.
- `mq135_average_mv` / `mq3_average_mv`: arithmetic means of 16 separate calibrated voltage conversions.

No average overwrites the original raw field. ADC calibration is voltage calibration, not gas calibration. Divider-derived sensor voltage still uses the documented nominal 10k/18k ratio; record measured resistor tolerances before treating it as accurate. MQ heater warm-up, response direction and drift require bench evidence. ADC input readability does not establish sensor presence; a floating input can produce plausible values.

### Reproducible compilation without installation

Existing CLI: `C:/Program Files/Arduino IDE/resources/app/lib/backend/resources/arduino-cli.exe`.
Existing core: ESP32 3.3.12. Existing library selection: `--libraries C:/Arduino/libraries` (Adafruit BME680 2.0.6, Unified Sensor 1.1.15, BusIO 1.17.4). The default sketchbook selection resolves a Unicode path that can fail compilation, so select the existing ASCII directory explicitly.

Copy the current sketch into `output/phase-1-sketch/IoTSenseLive/IoTSenseLive.ino` to satisfy Arduino's sketch-folder naming rule, then run:

```powershell
& 'C:/Program Files/Arduino IDE/resources/app/lib/backend/resources/arduino-cli.exe' compile --fqbn esp32:esp32:esp32 --libraries C:/Arduino/libraries --build-path './output/phase-1-build' './output/phase-1-sketch/IoTSenseLive'
```

This compiles only; it does not upload or install packages. Output and staging remain inside the project.

### Physical acceptance record to complete

| Check | Required evidence / pass condition | Result |
|---|---|---|
| Wiring | Power off before changes; BME 3.3 V/common GND/SDA21/SCL22; MQ135 GPIO34 and MQ3 GPIO35 through dividers | Pending |
| Divider | Record actual resistor values, 5 V supply, AO and divided ADC voltage using a meter; ADC pin within board limits throughout | Pending |
| Identity | Serial readback chip 0x61, address 0x76, low-gas variant 0 and successful configuration | Pending |
| Freshness | Save at least 30 consecutive JSON records; advancing sequence/index, fresh=true and nominal two-second cadence; record observed timing | Pending |
| Environment | Compare temperature/RH/pressure with reference instruments; record reference accuracy and agreed tolerance before judging pass | Pending |
| Heater | Record run-state/readback, warm-up duration and gas-valid/heater-stable flags; no gas value unless both flags set and resistance positive | Pending |
| Partial BME | If gas invalid but environment valid, website still displays measured temperature/RH/pressure and unavailable gas/score | Pending |
| Exact MQ counts | Same JSON frame and browser show identical raw counts for both channels, including 0 or 4095 if encountered | Pending |
| ADC calibration | Compare separate calibrated mV and 16-sample averages to meter at stable safe voltages; record errors and variance | Pending |
| MQ warm-up/drift | Follow exact module datasheets; record model, powered duration, 30-minute baseline trend, saturation and response direction | Pending |
| BME recovery | With power off disconnect BME, boot and capture three bounded attempts while MQ continues; power off/reconnect/reset and confirm recovery | Pending |
| In-service fault | Use an appropriate switched test fixture for fault injection; record failure and recovery within retry window; avoid live rewiring | Pending |
| MQ disconnected | Power off before disconnect; verify no software claim that a floating ADC proves a connected sensor | Pending |
| USB/reboot | Disconnect/reconnect USB, press reset and verify changed boot ID, reset history/trends and no replayed alerts | Pending |
| Freshness UI | Stop data for at least ten seconds; current score pauses, stale values labelled, history remains historical | Pending |

Physical results must include timestamps, firmware hash, reference instrument details and saved serial evidence. Source tests and compilation cannot fill these result cells.

### Current compile result

The revised staged sketch compiled successfully for `esp32:esp32:esp32` using the existing ESP32 3.3.12 core and explicitly selected existing ASCII library directory. Flash: **323,376 / 1,310,720 bytes**; globals: **23,892 / 327,680 bytes**. Initial compilation using the default Unicode sketchbook failed to resolve `Adafruit_Sensor.h`; explicit `--libraries C:/Arduino/libraries` resolved it. No packages were installed, system files changed, or firmware uploaded. The staging copy matches the source sketch by SHA-256.

Software verification: **26 tests passed**, TypeScript and Vite build passed. Hardware table entries remain pending.

### 6 November 2026 bench preflight

Windows reported no serial port through either .NET serial enumeration or the present Ports device class. The compiled ESP32 artifacts are present, and the staged sketch SHA-256 matches the current source. Upload and serial capture require a detected ESP32 COM port. Physical acceptance remains pending.

### COM13 flash and live serial check

Arduino CLI successfully flashed and verified the IoTSense build on the ESP32. A 115200 baud capture in `output/phase-1-com13.log` contains four consecutive canonical telemetry records (sequences 5–8). MQ-135 raw counts were 1621–1622 and MQ-3 counts were 1362–1366. All captured BME fields were unavailable, and the firmware reported a BME680 reading failure while continuing MQ telemetry. Browser display, BME measurements and full bench acceptance remain pending.

### Extended COM13 bench check

The 66-second baseline (`output/phase-1-com13-baseline.log`) captured 33 consecutive frames, sequences 76–108 on a single boot. MQ-135 ranged from 1594 to 1611, and MQ-3 from 1309 to 1377. BME environment validity was false for all 33 frames.

A diagnostic-only firmware update compiled and flashed successfully. In `output/phase-1-com13-bme-diagnostics.log`, BME initialization reads back chip 0x61 and CTRL_MEAS 0x8C. After the measurement fails at about 426 ms, CTRL_MEAS, field status and measurement index all read 0x00. The oversampling bits are also cleared. This is consistent with a sensor reset or an incorrect bus read during conversion. The capture does not identify the electrical cause. Next bench comparison: power down, isolate the MQ modules from the ESP32 supply, then repeat the BME680 capture with the same firmware. Full Phase 1 acceptance remains pending.

### Recovery with the installed wiring

The MQ modules are fixed in place. Firmware now starts in heated mode and switches to environmental measurements with gas conversion disabled for the rest of the boot after a BME measurement failure. The first bench test recovered temperature, humidity, and pressure but repeatedly reported measurement index 0xFF. Heater-off freshness now uses the installed driver's successful forced conversion and the idle status check. Heated mode retains the measurement index check. Gas remains unavailable with the heater off, so the physical hygiene estimate remains unavailable. The electrical cause of the heated failure is still unresolved.
Final COM13 verification (`output/phase-1-com13-recovery.log`): 14 consecutive frames, with eight consecutive valid environmental frames after heater-off recovery (sequences 6–13). Observed 28.71–28.72 C, 87.08–87.10 percent RH, and 919.31–919.32 hPa. Both MQ channels reported throughout. The ESP32 build and upload passed, as did all seven firmware contract checks.

### Consecutive environmental reading acceptance

A 66-second COM13 capture (`output/phase-1-com13-environment-run.log`) passed the 30-frame continuity check in heater-off mode. It contained 33 consecutive frames (sequences 32–64) on one boot. Every frame contained valid environmental readings and both MQ counts. Observed ranges were MQ-135 1597–1615, MQ-3 1197–1216, temperature 28.71–28.73 C, humidity 87.00–87.12 percent RH, and pressure 919.29–919.34 hPa.

Replayed the capture through the frontend serial processor in 47-byte chunks. All 33 frames were accepted exactly once with unchanged MQ counts and environmental values. Gas resistance remained null, and the hygiene evaluator returned no score or alert for every frame. This verifies the frontend data path by replay. Live browser display and instrument accuracy remain pending, and heated gas conversion still fails.

### ESP32 reset and recovery check

A COM13 reset produced a new boot ID and the IOTSENSE_JSON_V1 startup marker. The capture (`output/phase-1-com13-reboot.log`) includes two valid environmental frames before reset and eleven telemetry frames after reset. The first six post-reset frames report unavailable BME data during recovery. The next five contain valid heater-off environmental data. The local dashboard loaded and its serial picker opened. Live display acceptance still requires selecting COM13 in the picker and observing the incoming values.

### Live dashboard acceptance

Verified in the running Codex browser that North Wing · Washroom 1 displays live measured MQ-3 (1189 raw ADC), MQ-135 (1609 raw ADC), temperature (28.7 C), humidity (87.0 percent RH), and pressure (919.4 hPa). BME demo inputs were off. The banner correctly reported live environmental data and unavailable BME gas. Live display passes for the available channels. The score explanation still uses a generic BME reading failure label. Full Phase 1 acceptance still requires heated gas conversion and reference instrument checks.

### Integration Phase 1 software contract — 7 November 2026

Current source adds optional heater-enabled state, requested heater temperature/duration, and recovery reason to every JSON frame. The current requested profile is 300 C / 100 ms, falling back to zero heater temperature/duration after a heated conversion failure. Recovery reason is heated_conversion_failed. Older frames omit these fields and remain supported.

Gateway observations retain the profile and reason as metadata. Browser system health and session CSV expose these details. Both software consumers exclude gas when heater_enabled is explicitly false, even if contradictory validity flags appear. Environmental readings continue independently. No synthetic gas value or numeric score is generated by this contract change.

Verification passed: 27 frontend/firmware tests, 17 gateway tests, TypeScript/Vite production build, focused gateway static checks and replay of all 33 saved physical environmental frames through the current gateway. Firmware source SHA-256 is 2581D1E1B96B03955F60E45A12FF74A9A108734079F34275870D4BE5A3FB1219. The current build is staged under output/phase-1-sketch/IoTSenseLive. Physical connection work and flashing are deferred at the user's request.

Physical acceptance still needs the current heater-profile test, live capability metadata, instrument comparisons, warm-up/drift and the outstanding checklist items. Prior physical captures retain their original firmware provenance.
Current firmware compilation passed with installed ESP32 core 3.3.12 and existing Adafruit libraries. Flash usage is 324,048 bytes and global RAM is 23,908 bytes. This build has not been uploaded during this software-only increment.
