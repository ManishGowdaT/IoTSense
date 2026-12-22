# Phase 3 — Live provisional hygiene indicator

The authenticated dashboard shows a demo estimate when the stored operational score is unavailable and a fresh physical MQ-135 relative index is available. The calculation is 100 minus the relative index, rounded to an integer. Demo bands are Clean 80–100, Moderate 50–79 and Dirty 0–49. These bands classify the provisional estimate only. Actual washroom cleanliness remains unknown without approved calibration and independent evidence.

The existing five-second dashboard polling updates the estimate from the latest accepted event. Observations older than 30 seconds, future timestamps, invalid or missing indices and nonphysical sources are excluded. The room summary and detail show the demo estimate explicitly. Operational score records, alerts, cleaning verification and exports continue to use the existing approved backend evaluator.

Verification: 50 frontend/firmware contracts passed and the production build passed. Physical calibration and operational score acceptance remain pending.
