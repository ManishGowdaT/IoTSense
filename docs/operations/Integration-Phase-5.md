# Historical Integration Phase 5 — incidents and cleaning operations

> This document uses the earlier roadmap numbering. Under the active roadmap (`docs/audits/IoTSense_Complete_Phase_Wise_Implementation_Plan.md`), this work maps to later alert and cleaning phases. Active Phase 5 implementation is recorded in `docs/phase-5/Implementation-Record.md`.

The integrated workspace supports scoped incident acknowledgement/resolution, task creation linked to an incident, maintenance staff assignment and start/complete/cancel actions. Task rows display the persisted event timeline, notes and linked incident identity.

Completion uses the operator's entered note. Cancellation requires an entered reason. Empty completion notes are allowed by the existing API. Administrators create tasks and assign active staff from the same organization. Staff may start or complete their assigned tasks. Backend authorization remains the authority for every mutation.

Task and incident mutation paths now acquire PostgreSQL row locks before checking transitions. This serializes concurrent updates to the same record. Existing transition conflicts and audit/event persistence remain enforced.

## Verification on 8 November 2026

- Frontend TypeScript and Vite production build passed.
- Eleven targeted operations and ingestion tests passed, covering lifecycle, permissions, scope, persistence and telemetry-driven deduplication behavior.
- Focused backend static checks passed.

The tests use SQLite fixtures. PostgreSQL concurrent-request behavior and the newly wired form interactions still require a running-service/browser acceptance run. The upstream calibration and score-band approval gate remains open, so a real sensor-derived incident has not been claimed.

## Running-service acceptance

1. Run the isolated workspace and sign in as a facility administrator.
2. With an approved qualifying score event, acknowledge its incident and create a task linked to that incident.
3. Assign an active maintenance user in the same organization.
4. Sign in as the assigned worker and start the task, enter a completion note and complete it.
5. Reload and verify the linked incident, assignment, status and event timestamps persist.
6. Verify another worker cannot mutate the task and another organization cannot access it.
7. Submit simultaneous transition requests and confirm one transition succeeds while the other returns a state conflict.
8. Verify a cancellation with no reason is rejected and the entered reason persists for a cancelled task.

Files updated are frontend/src/features/live/PersistedWorkspace.tsx and backend/app/api/operations.py. This increment reuses existing API contracts and database fields.
