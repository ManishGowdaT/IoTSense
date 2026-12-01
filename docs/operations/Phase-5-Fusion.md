# Active Phase 5 — paper-aligned fusion

The active plan is `docs/audits/IoTSense_Complete_Phase_Wise_Implementation_Plan.md`. The older `Integration-Phase-5.md` is about incident/cleaning work from a previous roadmap.

## Engine behavior

`paper-fusion-v1` reads four physical channels with fixed weights:

| Channel | Weight | Unit |
|---|---:|---|
| MQ-135 relative index | 0.40 | `1` |
| BME680 gas resistance | 0.30 | `Ohm` |
| BME680 relative humidity | 0.20 | `%` |
| BME680 temperature | 0.10 | `Cel` |

MQ-3 and pressure are stored as context but do not contribute. Each weighted channel needs at least 3 fresh samples within 300 seconds, all marked valid and tied to the configured physical sensor. BME680 gas samples must also have `gas_valid=true` and `heater_stable=true` metadata. The score is unknown when any channel is missing, invalid, stale, simulated, uncalibrated, or under-covered.

For each channel, the median is mapped linearly between reviewed `clean_reference` (risk 0) and `concern_reference` (risk 100), clamped to 0–100. The direction is determined by the two anchors, so a decreasing gas-resistance response is supported. The weighted contamination index is the sum of `weight × normalized channel risk`; the hygiene indicator is `round-half-up(100 − weighted contamination index)`. Classification uses the explicitly approved `HYGIENE_SCORE_*` bands. Without those approved bands, no numeric score or classification is persisted.

The server default is `HYGIENE_SCORE_ENGINE=hygiene-v1`. Do not switch it to `paper-fusion-v1` until Phase 1 physical verification and Phase 4 site characterization/approval have passed. No calibration or score-band defaults are supplied by the code.

## Approved calibration file format

Use one registered facility UUID, one versioned approval record, and exactly four channel records. Each clean/concern anchor must come from the reviewed physical dataset for that channel. The hash is SHA-256 of the retained evidence file. This template intentionally contains placeholders and is not valid input until replaced with approved real evidence:

```json
{
  "site_id": "<registered-facility-uuid>",
  "version": "<reviewed-site-calibration-version>",
  "approval": {
    "status": "approved",
    "approved_by": "<authorized-reviewer>",
    "approved_at": "<timezone-aware-approval-timestamp>"
  },
  "channels": [
    {
      "sensor_id": "<registered-mq135-sensor-uuid>",
      "sensor_key": "mq135",
      "metric": "relative_index",
      "unit": "1",
      "clean_reference": "<measured-value>",
      "concern_reference": "<measured-value>",
      "dataset_sha256": "<64-hex-character-dataset-hash>"
    },
    {
      "sensor_id": "<registered-bme680-sensor-uuid>",
      "sensor_key": "bme680",
      "metric": "gas_resistance_ohm",
      "unit": "Ohm",
      "clean_reference": "<measured-value>",
      "concern_reference": "<measured-value>",
      "dataset_sha256": "<64-hex-character-dataset-hash>"
    },
    {
      "sensor_id": "<registered-bme680-sensor-uuid>",
      "sensor_key": "bme680",
      "metric": "relative_humidity_pct",
      "unit": "%",
      "clean_reference": "<measured-value>",
      "concern_reference": "<measured-value>",
      "dataset_sha256": "<64-hex-character-dataset-hash>"
    },
    {
      "sensor_id": "<registered-bme680-sensor-uuid>",
      "sensor_key": "bme680",
      "metric": "temperature_c",
      "unit": "Cel",
      "clean_reference": "<measured-value>",
      "concern_reference": "<measured-value>",
      "dataset_sha256": "<64-hex-character-dataset-hash>"
    }
  ]
}
```

Keep the dataset, label protocol, and signed approval in access-controlled research storage, not Git. Validate from the backend directory first; validation leaves the database unchanged:

```powershell
Set-Location <IoTSense-project>\backend
./.venv/Scripts/python.exe -m scripts.configure_fusion_calibration `
  ..\secrets\approved-fusion-calibration.json
```

After confirming the registered IDs, facility, evidence hashes, approval and approved score-band settings, explicitly apply:

```powershell
./.venv/Scripts/python.exe -m scripts.configure_fusion_calibration `
  ..\secrets\approved-fusion-calibration.json --apply
```

Then set these reviewed backend environment values and restart the service:

```text
HYGIENE_SCORE_ENGINE=paper-fusion-v1
HYGIENE_SCORE_CLEAN_MIN=<reviewed integer>
HYGIENE_SCORE_MODERATE_MIN=<reviewed integer>
HYGIENE_SCORE_BANDS_VERSION=<reviewed version>
HYGIENE_SCORE_APPROVED_BY=<authorized approver>
```

The ingestion transaction persists a versioned score explanation and per-reading `ScoreInput` contributions. The scoped live washroom API groups those rows per channel and returns the configured weight, total weighted contamination points, normalized risk and sample count. It does not create fusion alerts; alert timing/state is a later roadmap phase. If any required channel is unavailable, the API persists an unknown score with an explanation. The raw readings and their original quality values remain unchanged.

## Current evidence

No approved site calibration or score-band configuration is available. The default remains `hygiene-v1`, and no Phase 5 operational score is claimed. See `docs/phase-5/Implementation-Record.md`.
