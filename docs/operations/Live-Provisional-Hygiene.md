# Phase 3 — Live provisional hygiene indicator

The authenticated dashboard shows a demo estimate when the stored operational score is unavailable, a fresh physical MQ-135 relative index is available, and a local reference is configured for the reporting device. The score is rounded from 100 × (1 − max(0, current index − reference index) / (100 − reference index)). This assigns 100 at the reference and zero at full-scale response. Demo bands are Clean 80–100, Moderate 50–79 and Dirty 0–49. These bands classify the provisional estimate only. Actual washroom cleanliness remains unknown without approved calibration and independent evidence.

The existing five-second dashboard polling updates the estimate from the latest accepted event. Observations older than 30 seconds, future timestamps, invalid or missing indices and nonphysical sources are excluded. The room summary and detail show the demo estimate explicitly. Operational score records, alerts, cleaning verification and exports continue to use the existing approved backend evaluator.

Verification: 50 frontend/firmware contracts passed and the production build passed. Physical calibration and operational score acceptance remain pending.

## Local reference update

On 22 December 2026 the user identified their current room as clean. Twelve genuine MQ-135 samples between 21:55:03 and 21:56:53 IST had a median relative index of 57.30 (range 55.51–63.30). The reference is stored in the ignored local frontend environment as VITE_DEMO_REFERENCE_INDEX and VITE_DEMO_REFERENCE_DEVICE_ID. Full-scale 100 is an assumed demonstration endpoint, not an independently established contamination reference. The recorded samples support a provisional room-relative indicator only.

Browser verification showed sequence 91, relative index 60.56, score 92 (Clean), followed by sequence 92 with score 80 (Clean). All 51 frontend/firmware contracts passed, and the production build passed.
