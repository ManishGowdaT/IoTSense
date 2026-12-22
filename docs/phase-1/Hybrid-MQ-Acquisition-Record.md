# Hybrid Phase 1 — MQ acquisition

Implemented firmware 1.2.0 with BME680 acquisition disabled by default. The optional acquisition path remains available through the compile-time switch after a verified repair. I2C startup, heater configuration and retry scheduling are bypassed in MQ-only mode. Existing GPIO34/GPIO35 mappings, ten-second sampling, raw ADC counts, separate calibrated millivolts, average conversions, boot identification and network/USB contracts remain in use.

The serial frame explicitly identifies disabled BME680 acquisition with bme680_enabled=false, missing quality and null values. The gateway retains legacy frame compatibility, rejects contradictory valid measurements from a disabled BME680 and records the acquisition state in BME observation metadata. No external environmental data enters physical telemetry.

## Verification

- ESP32 Dev Module compilation passed using installed ESP32 core and Adafruit libraries: 390892 bytes flash (29%), 30212 bytes global memory (9%).
- Frontend and firmware contracts: 47 passed.
- Gateway: 21 passed.
- Windows serial enumeration returned no ports after compilation. Upload and new physical telemetry verification are pending. Earlier firmware 1.1.0 hardware observations are historical evidence.

## Hardware acceptance

Reconnect ESP32, upload firmware 1.2.0 and capture successive genuine ten-second frames. Confirm non-saturated MQ counts, separate raw/millivolt/average values, null missing BME readings, absence of BME retries and successful gateway persistence. Verify divider safety and calibration separately. Software gate passed; hardware gate pending.
