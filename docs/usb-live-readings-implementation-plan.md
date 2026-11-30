# IoTSense: USB sensor readings and website hygiene score

## Goal and scope

Connect the existing ESP32 USB firmware to the existing React website. Assign the device to **North Wing · Washroom 1**. Show actual MQ-135, MQ-3 and BME680 readings, a transparent estimated hygiene score, status, and session history.

Keep the existing architecture: ESP32 → USB Serial → browser Web Serial → React state → existing score calculator → existing pages. This stage requires no backend or network telemetry. The website must be open on the computer physically connected to the ESP32.

## Findings from the current project

- `firmware/esp32/IoTSenseLive.ino` now prints multiline hardware validation reports every two seconds. MQ-135 is GPIO34, MQ-3 is GPIO35, BME680 is address 0x76.
- `frontend/src/features/live/serial.ts` recognizes older single-line `MQ-3 ... Raw = ...` reports and older JSON telemetry. It does not recognize the new multiline MQ reports.
- Both parser paths currently generate simulated BME680 values, even when real BME680 fields arrive. Remove this behavior from the live hardware path.
- The frontend assumes a 10k/22k MQ-135 divider. Current hardware uses 10k/18k for both MQ modules; correct that conversion.
- `frontend/src/features/live/hygiene.ts` already implements the requested Gas/VOC score and cleaning bonus. Missing gas resistance currently becomes zero contamination; fix this before using real sensor failures.
- `frontend/src/App.tsx` already stores readings/history and renders live score panels, but several live labels still hardcode “BME680 simulated.” Connection state also needs to respond to EOF, unplugging, and stale data.

## Phase 1 — Define the USB reading contract

Preserve the readable Serial Monitor reports. Add one newline-delimited JSON `telemetry` record per sample to the same serial stream. The browser will consume structured records and ignore report text for this firmware, preventing duplicate updates. Keep old-format support isolated if still needed.

Example contract (sample values only):

```json
{"type":"telemetry","schema_version":1,"device_id":"ESP32-WASH-001","sequence":1,"uptime_ms":2000,"mq135_raw":677,"mq3_raw":880,"mq135_pin_voltage_v":0.546,"mq3_pin_voltage_v":0.709,"mq135_relative_index":16.53,"mq3_relative_index":21.49,"combined_gas_index":19.01,"gas_status":"GOOD","bme680_valid":true,"temperature_c":25.2,"humidity_pct":58.7,"pressure_hpa":1014.1,"gas_resistance_kohm":87.08,"bme680_simulated":false}
```

When a BME reading fails, send `bme680_valid:false` and `null` for its current values. Continue sending valid MQ readings. Never serialize NaN/Infinity or silently reuse a prior BME value as current. Preserve the safe halt on BME initialization failure at 0x76; report a structured startup error so the website can explain it.

Keep firmware temperature offset at 0.0 initially, all configured oversampling/heater settings, 12-bit ADC, ADC_11db on GPIO34/35, and the two-second sample schedule. GPIO voltage remains an estimate based on the baseline ADC conversion; sensor-side voltage is separately derived using (10+18)/18. Raw ADC is the unmodified hardware count. Relative indices remain raw/4095×100.

Deliverable: one versioned, complete serial record per acquisition cycle, with explicit validity and units.

## Phase 2 — Receive real data in the browser

Update `frontend/src/features/live/serial.ts`:

1. Retain the Connect ESP32 user gesture and 115200 baud connection.
2. Decode chunked UTF-8 and buffer newline-delimited records; handle multiple records per chunk and records split across chunks.
3. Validate schema version, finite values, ADC range 0–4095, and explicit BME validity. Allow null BME fields only for failed readings.
4. Preserve incoming MQ raw counts exactly. Use received voltage/index values or documented derivations; do not smooth or replace raw values.
5. Use actual BME fields; remove simulated fallback from hardware mode. Update `LiveReading` types to represent unavailable values and quality explicitly.
6. Ignore report text in structured mode. Bound the input buffer and discard malformed records without corrupting the next valid record.
7. Release reader locks and close the port after disconnect/error/EOF. Return lifecycle events to React, not just a status string.

Deliverable: React receives one valid reading per firmware sample without fabricated values.

## Phase 3 — Calculate and explain the score

Extend the existing `hygiene.ts` calculator rather than introducing another scoring service.

Preserve the earlier requested hygiene formula:

- Gas = clamp((MQ-135 raw − 300)/(1800 − 300), 0, 1).
- VOC proxy = clamp((150 − BME gas resistance in kΩ)/(150 − 10), 0, 1).
- Dirty index = 0.5×Gas + 0.5×VOC.
- Raw hygiene score = 100 − 100×Dirty index.
- MQ-3 relative cleaning input = clamp((MQ-3 raw − 300)/(1500 − 300), 0, 1).
- Existing optional cleaning bonus = 10 when that input is at least 0.6 and humidity rises at least 0.15 percentage points from the previous valid sample in the same connection session.
- Final score = round(clamp(raw score + bonus, 0, 100)). Clean ≥80; Moderate ≥50 and <80; Dirty <50.

Retain these as visible prototype parameters, pending baseline calibration. Label the output **Estimated hygiene score**. The BME resistance response is a VOC proxy, and the cleaning rule indicates possible activity; neither establishes calibrated concentration or verified cleaning.

Keep the firmware's Combined Gas Index separate: average of the two full-range ADC indices, with GOOD/NORMAL/POOR/CRITICAL bands at 25/50/75. It is a distinct metric and must not be renamed hygiene score.

If required BME input is unavailable, show “Score unavailable — BME680 reading failed” while MQ readings continue updating. Do not interpret missing gas resistance as clean. Apply no cleaning bonus without two valid adjacent session samples and valid humidity. An invalid/stale sample breaks trend continuity. Show each component and bonus so the displayed score can be reproduced from the readings.

Deliverable: a single deterministic score result and quality state shared by all views.

## Phase 4 — Connect all relevant website views

Update existing components in `frontend/src/App.tsx` using shared live state:

- Dashboard: real sensor cards, latest score/status, combined gas index, last reading time, and Washroom 1 row.
- Washrooms and washroom detail: identical current score/status for North Wing · Washroom 1; actual temperature, humidity, pressure, gas resistance, MQ counts, ADC voltages and indices.
- Sensor detail and hygiene analysis: correct sensor/pin identity, source labels, units, normalization ranges and score breakdown.
- Cause identification: show existing heuristic assessments only when valid history exists; describe them as possible causes.
- Analytics: plots derived from actual session samples and timestamps, with gaps for failed BME readings; remove sample graphs from the live room's views.
- Alerts: one session alert per transition into Dirty, with timestamp and room; avoid generating another alert every two seconds. Leave unrelated demo incidents explicitly marked as samples.
- Devices and system health: connection state and BME read quality from this session. Remove hardcoded simulated labels for the live device.
- Export: export real session readings, validity, score inputs and score, with units in headers.

Only this room receives the device readings. Other rooms remain clearly marked demo records. Existing facility filters must still apply.

## Phase 5 — Handle connection and freshness

Use states: disconnected, requesting permission, connected/waiting, receiving, stale, error. A browser cannot silently open a new serial port; first connection requires clicking Connect ESP32 and selecting the port.

- Instruct the user to close Arduino Serial Monitor/Plotter before connecting; only one app can own the COM port.
- Use Chrome/Edge with Web Serial on localhost or HTTPS and feature-detect support.
- Prevent repeated connection attempts while connecting; provide Disconnect and clear recovery messages.
- Mark readings stale after 10 seconds without valid telemetry. Retain the last values with their timestamp but suspend current score/status and trend-based actions.
- On unplug/EOF, release resources and update the visible state immediately.
- Reset sequence-dependent history/trends on reconnect or firmware reboot; never compare humidity across sessions.
- Keep bounded in-memory session history (for example, 900 samples ≈30 minutes at two-second sampling). History resets on refresh; CSV export preserves a copy. No durable backend storage is implied.

## Phase 6 — Verify the complete path

1. Compile the sketch for `esp32:esp32:esp32` with installed ESP32 core and Adafruit dependencies. Use a sketch folder matching the `.ino` name for Arduino CLI compilation without restructuring the project.
2. Upload and inspect Serial Monitor readings; confirm BME680 0x76 and current pin assignments.
3. Close Serial Monitor, run the existing frontend, connect from its button, and confirm first live readings arrive within approximately five seconds after firmware startup.
4. Confirm raw MQ counts equal the transmitted record exactly and BME cards show received values. Use captured firmware records for repeatable comparison rather than two different-time samples.
5. Test parser fragmentation, multiple records, invalid JSON, missing fields, BME failures, and duplicate/update behavior.
6. Verify score math, clamping, 50/80 hygiene boundaries, 25/50/75 gas boundaries, bonus conditions, and unavailable inputs.
7. Verify unplug, stale data, reconnect, rejected permission and occupied COM port handling.
8. Run `npm run build` in `frontend` and review relevant pages for consistent room, readings, status and source labels.

Completion criteria: one USB-connected ESP32 supplies actual readings to every relevant Washroom 1 view; a reproducible estimated score updates every valid cycle; failed or stale readings cannot produce a misleading current score.

## Files expected to change during implementation

- `firmware/esp32/IoTSenseLive.ino`: structured serial telemetry alongside validation reports.
- `frontend/src/features/live/serial.ts`: parsing, validation, real BME values, updated reading types and lifecycle events.
- `frontend/src/features/live/hygiene.ts`: explicit validity and transparent score calculation.
- `frontend/src/App.tsx`: shared room result, live views, connection quality, actual history/export and session alerts.
- Small parser/score helper modules or focused checks only if needed to keep responsibilities clear.

Implementation order: serial contract → parser/types → score quality → page wiring/history → connection recovery → compile/build and hardware acceptance checks.

## Implemented behavior and operation

- Firmware sends one schema-version-1 telemetry record every two seconds alongside readable Serial Monitor output. Upload the updated `firmware/esp32/IoTSenseLive.ino`; the earlier text-only sketch will not produce the new website contract.
- Browser hardware mode accepts physical readings only. It preserves MQ counts, handles BME failures without fabricated environmental data, and shows current score availability.
- Washroom 1 uses the existing estimated score rule. Combined Gas Index remains a separate metric. Invalid, stale, skipped, or rebooted samples cannot trigger a humidity-based bonus across the gap.
- Dashboard, room/sensor details, analysis, causes, device health, live analytics and session export use the current USB session. Other devices/rooms remain labeled sample fixtures.
- Graphs preserve missing score samples and time gaps. Incidents are created on transitions into Dirty, with a fixed event timestamp and a separate acknowledgment for each event.
- History keeps up to 900 readings in memory. Reconnects and firmware reboots start a fresh trend history; CSV export is available on Analytics. Refreshing the website clears browser-session data.

To run:

1. In Arduino IDE, save/upload the updated firmware as the `IoTSenseLive` sketch with ESP32 Dev Module selected and the correct COM port. Keep BME680 at 0x76, MQ-135 GPIO34, MQ-3 GPIO35, and both voltage dividers.
2. Close Arduino Serial Monitor and Serial Plotter to release the COM port.
3. In PowerShell, run `cd "C:\Users\Manish gowda\Downloads\IoTSense\frontend"` and `npm run demo`.
4. Open the localhost URL printed by Vite in Chrome or Edge, go to the dashboard, click Connect ESP32, and select its COM port.
5. Open North Wing · Washroom 1 to see readings and estimated score; use Analytics to inspect/export the actual session.

Physical acceptance checks still require the connected board: uploading the firmware, confirming actual hardware values, and checking unplug/reconnect behavior in the browser. Browser permission requires a user click.

Verification completed:

- ESP32 Dev Module firmware compiled successfully with ESP32 core 3.3.12, Adafruit BME680 2.0.6, Unified Sensor 1.1.15 and BusIO 1.17.4. Program storage: 319,764 bytes; global RAM: 23,844 bytes.
- The compile used temporary copies of the installed sensor libraries because header discovery failed from the existing Unicode OneDrive path. Installed libraries were not changed.
- Frontend TypeScript and Vite production build passed.
- Mock USB-stream checks passed for fragmented records, exact MQ/BME values, invalid records, BME failures, duplicates/reboots, EOF cleanup, manual disconnect, occupied ports, score boundaries, bonus conditions and gaps in trend continuity.
