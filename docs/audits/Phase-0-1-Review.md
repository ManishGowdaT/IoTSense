# Phase 0–1 acceptance review — 2 November 2026

> Historical acceptance under the then-current shorter Phase 0–7 integration roadmap. It is not acceptance of Phase 0 under the 30 November 2026 13-phase research/engineering roadmap. See `IoTSense_Complete_Phase_Wise_Implementation_Plan.md` and `../phase-0/phase-status-crosswalk.md` for the current phase numbering and status.

This report supersedes the earlier review on the same date. Scope follows the current project-specific Phase 0–7 roadmap (eight numbered phases), not the legacy greenfield UX plan. Implementation was approved by the user. Existing uncommitted work was preserved; backend, schema and deployment were not changed.

## Workflow after implementation

ESP32 → exact single-conversion MQ counts plus separate calibrated/averaged ADC measurements → BME forced conversion and quality diagnostics → newline JSON → bounded streaming browser decoder → boot/sequence acceptance → per-source display, historical records and explicitly estimated score. The durable gateway/backend path from later phases is unchanged.

The browser uses canonical JSON once it sees the current firmware header or JSON marker. It does not deliver the readable text copy of a canonical measurement, regardless of JSON delay. Older text-only sketches retain delimiter-based support. Legacy dual-output sketches without any protocol marker cannot provide perfect cross-format identity; reconnect with the current firmware for canonical acceptance. Equal ADC values in distinct sequences are retained.

## Exact files changed

| File | Change |
|---|---|
| frontend/src/features/live/serial.ts | Reusable byte-stream processor, UTF-8 reconstruction, bounded whole-line rejection, no idle/timeout sample completion, canonical arbitration, boot identity/replay handling, independent environment quality, separate ADC metadata, opt-in BME sample helper |
| frontend/src/features/live/hygiene.ts | Boot/gap trend boundaries, invalid ADC and explicit current-age gates, simulated inputs excluded from alerts/cleaning/trend evidence |
| frontend/src/App.tsx | Boot-aware history reset, default-off BME demo checkbox locked during connection, independent environment labels, stale labels, calibrated/averaged ADC details, expanded CSV source/boot/ADC/freshness metadata |
| frontend/src/features/live/LiveWorkspace.tsx | Corrected alternate-workspace source wording and added source/boot/ADC export fields |
| frontend/tests/live-serial.test.mjs | Fragmentation, UTF-8, CRLF, delayed canonical JSON, replay, reset, oversize/malformed recovery, partial BME, opt-in demo and ADC preservation regressions |
| frontend/tests/live-hygiene.test.mjs | Boot-boundary, failed-gap and stale-current evidence regressions |
| firmware/esp32/IoTSenseLive.ino | BME configuration/identity readback, freshness index/timing diagnostics, bounded I2C timeout, independent environment JSON, expanded boot identity, separate calibrated ADC and 16-sample means |
| firmware/esp32/tests/firmware-contract.test.mjs | Gas-register, retry-preservation, environmental independence, ADC and diagnostic source checks |
| docs/hardware/Phase-1-Validation-Record.md | Installed-driver evidence, build method, measurement meanings and physical checklist |
| docs/audits/Phase-0-1-Review.md | This acceptance report |

## Source and state rules

Physical USB mode does not substitute synthetic BME values. BME demo inputs are explicitly opt-in before connection, labelled simulated, and never create operational alerts or cleaning evidence. Real valid BME readings remain physical even when the optional fallback is enabled. Missing and invalid BME are distinguished in the parser source metadata; stale current readings are suppressed at the app boundary. Historical values retain their original acquisition source and are not new live evidence. CSV includes export-time freshness and boot identity.

Valid temperature/RH/pressure survive unavailable gas. The full demo hygiene estimate remains unavailable without valid gas (unless the explicitly selected demo fallback is active). Relative MQ indices and hygiene estimates remain experimental, not concentration or cleanliness certification. No sensor values were synthesized to obtain passing physical-mode tests; test fixtures are isolated controlled inputs.

The browser rejects repeated sequences within one boot, accepts a changed boot even with greater uptime, and keeps a bounded 128-entry retired-boot replay cache. Old firmware without boot IDs uses decreasing uptime as a documented fallback. History and cleaning trends reset at connection/device/boot boundaries.

## Verification

- Frontend plus firmware source-contract suite: **26 passed**.
- TypeScript check and Vite production build: **passed**.
- Firmware compilation: **passed** for ESP32 Dev Module with installed core 3.3.12 and Adafruit BME680 2.0.6; flash 323,376 bytes, globals 23,892 bytes. Staged sketch and source hashes match.
- No firmware upload, physical measurements or database operations were performed.

The regression tests exercise every two-chunk byte boundary of canonical JSON with UTF-8/CRLF, one-byte legacy text chunks, a delayed JSON interval exceeding the former timeout, identical-valued successive measurements, malformed and oversized frame recovery, reconnect reset, higher-uptime reboot identity, retired boot replay, independent BME environment, calibrated ADC preservation and unavailable/simulated/stale score constraints. Firmware contract tests inspect source and do not replace compilation or hardware testing.

## Acceptance decision

Phase 0 software acceptance gates are met by the targeted automated tests and successful frontend build. Final physical Web Serial/browser acceptance remains pending on the attached ESP32; no hardware success is implied. Phase 1 is prepared for bench verification, not physically accepted. Follow the exact checklist in docs/hardware/Phase-1-Validation-Record.md and record actual evidence before declaring Phase 1 complete.

Remaining limits: unmarked legacy mixed text/JSON streams lack reliable identity; ADC calibrated and raw conversions are distinct samples; nominal divider voltages require meter verification; configuration register checks do not independently validate compensation/heater temperature; no visual browser session or physical fault injection was performed during this change.
