# Phase 2 — Backend data and identity

**Roadmap:** `docs/audits/IoTSense_Complete_Phase_Wise_Implementation_Plan.md`
**Software gate:** Complete, 1 December 2026
**Physical hardware gate:** Not part of Phase 2; Phase 1 physical acceptance remains pending.

## Scope and findings

The required organization → facility → washroom → device → sensor data model, user roles, cookie-backed identity, device provisioning, revocation, and key rotation were already present. Provisioning creates a high-entropy credential, returns it in that response only, and stores its SHA-256 digest. Tenant filtering and cross-tenant not-found behavior are enforced in the device and user routes. No schema change was needed.

This implementation adds regression tests for the Phase 2 acceptance behaviors without expanding into calibration, research inspection, or split/checkpoint schemas owned by later roadmap phases.

## Verification

- Fresh disposable PostgreSQL database migrated through `0004_in_app_notifications`; `alembic check` found no model/schema drift. Evidence is recorded in `../phase-0/Phase-0-Acceptance-Record.md` (1 December follow-up). No application data was reset or deleted.
- `backend/tests/test_identity_provisioning.py`: **6 passed**. Covers organization-scoped device/user lists, cross-tenant device lookup/provision denial, role rejection, one-time device credential hash persistence, key rotation, revocation, and revoked-key rotation rejection.
- Full backend suite: **49 passed, 1 skipped, 0 failed** (19 subtests). The existing Redis integration test is skipped because its optional Redis CI service is not configured.
- `ruff check tests/test_identity_provisioning.py`: passed. `git diff --check`: passed.

## Files changed for Phase 2

- `backend/tests/test_identity_provisioning.py` — focused identity/provisioning regression suite.
- `docs/phase-2/Implementation-Record.md` — scope and acceptance evidence.
- `docs/phase-0/phase-status-crosswalk.md` — current phase status and evidence pointers.

## Acceptance notes

Phase 2's software gate is satisfied against the active roadmap. Database migration evidence is local development evidence; deployment provisioning and production security operations remain under later release/deployment gates. No Phase 3 work is included.
