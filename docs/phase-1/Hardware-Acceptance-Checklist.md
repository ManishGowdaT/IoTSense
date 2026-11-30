# Phase 1 physical hardware acceptance checklist

**Status: PENDING.** Firmware compilation, source tests and a USB port appearing in the browser do not prove the sensor or wiring works. Record actual observations; do not mark a check passed based on expected values.

## A. Confirm installed identity and pin map

With power disconnected, inspect the actual board and modules and record the ESP32 board model, BME680 board/markings and each wire end-to-end. The project record expects:

| Channel | Recorded connection | What to verify physically |
|---|---|---|
| BME680 | 3.3 V, GND, SDA GPIO21, SCL GPIO22, I2C `0x76` | Confirm module identity, pin labels, supply and wiring; firmware reports chip ID `0x61` at address `0x76`. |
| MQ-135 | 5 V/VIN, shared GND, AO through divider to GPIO34; DO unused | Trace AO through the resistor divider to GPIO34. GPIO34 is input-only. |
| MQ-3 | 5 V/VIN, shared GND, AO through divider to GPIO35; DO unused | Trace AO through the resistor divider to GPIO35. GPIO35 is input-only. |

If the physical pinout differs, stop and correct the configuration based on the actual board rather than guessing or moving wires while powered.

## B. Verify ESP32 ADC voltage safety before connecting AO

1. Keep each MQ AO wire disconnected from the ESP32 ADC while measuring.
2. Measure and record the actual top and bottom resistor values for each divider. Confirm the wiring has the sensor output feeding the upper resistor, the divider junction going to the ESP32 ADC, and the lower resistor returning to common GND.
3. Power the MQ modules and measure the divider junction relative to ESP32 GND over the expected sensor output range. Record minimum and maximum.
4. **Do not connect the junction to GPIO34/35 if the maximum exceeds 3.3 V.** Do not connect raw sensor AO directly to an ESP32 GPIO.
5. Power down before reconnecting the junction to the ADC input.

| MQ channel | Top resistor (measured) | Bottom resistor (measured) | Junction min (V) | Junction max (V) | Safe ≤3.3 V? |
|---|---:|---:|---:|---:|---|
| MQ-135 / GPIO34 | Pending | Pending | Pending | Pending | Pending |
| MQ-3 / GPIO35 | Pending | Pending | Pending | Pending | Pending |

The firmware's `analogReadMilliVolts()` and divider-based sensor-voltage values are estimates until compared against a trusted meter. Raw ADC counts are retained unchanged; averages never replace them.

## C. Verify BME680 and 30 scheduled telemetry records

1. Close Arduino Serial Monitor/Plotter and any other COM13 client. Connect only through the IoTSense browser's **Connect ESP32** action at 115200 baud.
2. Confirm startup says BME680 initialization/configuration succeeded at fixed `0x76`, chip ID is `0x61`, and configured oversampling/filter/heater readback succeeds.
3. Collect at least 30 consecutive JSON telemetry records. Confirm sequence increments by one, `boot_id` stays constant, and reception cadence is about 10 seconds after conversion completion. Record observed timestamps and any gaps.
4. Confirm each record retains the exact MQ-135/MQ-3 raw values and includes distinct calibrated mV and averaged values.
5. Confirm BME temperature, RH and pressure are plausible and change sensibly with the environment. Compare temperature/RH with a separate reference instrument; record difference. Pressure is emitted in Pa (the browser may also show the equivalent hPa).
6. Confirm gas resistance is emitted in ohms only when both gas-valid and heater-stable bits are true. Otherwise the gas field remains null and its state is visible; environmental readings may remain valid.
7. Follow the exact module manufacturer's required warm-up/burn-in duration. Do not invent a generic warm-up time. Note how gas resistance settles and drifts after warm-up; MQ response index is relative only, not ppm.

| Measurement | Reference / result | Difference / notes |
|---|---|---|
| BME680 temperature | Pending | Pending |
| BME680 relative humidity | Pending | Pending |
| BME680 pressure | Pending | Pending |
| Heater/gas status behavior | Pending | Pending |
| 30-record interval and gaps | Pending | Pending |
| MQ raw / ADC mV / averaged fields | Pending | Pending |
| Stabilization and drift observation | Pending | Pending |

## D. Reboot, sensor loss and recovery

Perform physical disconnects only in a safe, powered-down state unless the sensor board manufacturer explicitly permits hot-plugging.

1. Press ESP32 EN/RESET and wait for the next record. Verify `boot_id` changes, sequence restarts in the new boot, and the browser accepts the new session without joining trends across boots.
2. Power down, disconnect the BME680 I2C module, repower, and verify environment/gas fields are `missing` or `invalid` while both MQ records continue. Restore BME680 power/wires and verify bounded retries rediscover it.
3. Power down, disconnect one MQ analog module/divider at a time, then power up. Verify the other channels continue, missing/invalid state is not carried forward as a new measurement, and reconnecting the channel resumes records. Because an analog input can float to plausible values, do not treat ADC readings alone as proof that the MQ module is connected.
4. Verify no simulated BME data appear on the physical path. External Bengaluru weather, if shown, remains explicitly separate and is never used as washroom sensor data.
5. Confirm no physical hygiene score or alert is created from the currently uncalibrated MQ inputs. Phase 5 calibration/scoring is not part of this gate.

| Test | Actual result / log evidence | Pass/Fail |
|---|---|---|
| ESP32 reboot changes `boot_id` | Pending | Pending |
| BME disconnect keeps MQ telemetry | Pending | Pending |
| BME reconnect is recovered | Pending | Pending |
| MQ-135 disconnect/reconnect | Pending | Pending |
| MQ-3 disconnect/reconnect | Pending | Pending |
| No simulation or physical score/alert leakage | Pending | Pending |

**Phase 1 hardware gate:** pending until the rows above have observed evidence and every required safety/readings/recovery check passes.
