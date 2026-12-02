# Phase 11 Implementation Record

**Recorded:** 2 December 2026  
**Status:** Partial; local software checks pass, external deployment/security acceptance remains pending.

## Implemented in this increment

- GitHub Actions now cancels superseded runs for the same workflow/ref and applies explicit per-job runtime limits (frontend 15m, backend 30m, gateway 15m, firmware compile 30m).
- PostgreSQL CI now runs `alembic check` after upgrading to head and again after downgrade/re-upgrade. This verifies ORM/migration parity at both schema checkpoints in CI.
- Existing CI continues to cover frontend tests/build/npm audit, backend tests/Ruff/pip audit/PostgreSQL migration rollback, gateway tests/pip audit, firmware contracts, and the pinned ESP32 core/library compile.
- Existing release guidance remains in `docs/deployment/Phase-7-Release-Runbook.md`; it covers production configuration, TLS termination assumptions, roles/CSRF/tenant checks, backup/restore rehearsal, rollback and live hardware demonstration steps.

## Local verification (2 December 2026)

- Backend: **92 passed, 1 optional skip, 19 subtests passed** (`pytest -vv -s`).
- Frontend and firmware contracts: **45 passed** (`npm test -- --run`).
- Frontend TypeScript check and production build: **passed** (`npm run build`).
- Gateway: **18 passed** (`unittest discover`).
- Backend CI's focused Ruff check (`ruff check --select F app tests`) passed; the Phase 10 gateway fault-matrix Ruff check passed.
- The GitHub workflow was edited locally but has not yet run on GitHub. CI dependency audits and firmware compilation were not rerun in this Phase 11 turn.

## Acceptance boundaries

- The new `alembic check` workflow commands have not executed against PostgreSQL in this environment. The local PostgreSQL service is unavailable under the previously recorded sandbox restrictions. Migration 0007 therefore remains unverified against a running disposable database.
- TLS, proxy headers, cookies, production host/CORS policy, and Redis TLS requirements are configured and covered by tests, but there is no deployed HTTPS endpoint or proxy to validate.
- Backup/restore instructions exist and an older isolated rehearsal is recorded in Phase 0 evidence; a current backup/restore rehearsal, rollback exercise, retention review, and recovery-time objective are not verified here.
- Monitoring currently consists of application logs, request IDs, health/readiness endpoints, and the worker's error logging. External metrics, alert routing, dashboards, and on-call procedures remain unimplemented/unverified.
- End-to-end physical ESP32 → gateway → API → PostgreSQL behavior, serial disconnect/reconnect, and hardware acceptance remain physical checks.
- Workflow actions still use version tags such as `@v4`; immutable commit-SHA pinning and independent workflow supply-chain review remain open.
- Phase 9 acceptance items remain open, including applying migration 0007 and protocol/UI owner review. Phase 11 does not override those gates.

## Phase 11 status

Phase 11 remains **partial**. The local checks and CI definition are improved, but CI must pass on GitHub and the deployment, restore, monitoring, and physical workflow checks need evidence before acceptance.
