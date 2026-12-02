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
- GitHub Actions run **#27** for commit `49a0b268c239cac6d2e89141d2acb9894f45d640` completed successfully across frontend, backend, gateway, and firmware-build jobs. This verified frontend tests/build/`npm audit`, backend tests/lint/migrations/`pip-audit`, gateway tests/`pip-audit` and firmware contracts, plus ESP32 Dev Module compilation with the workflow-pinned core and libraries.
- The run exposed and this increment fixed two firmware compilation errors: explicit prototypes for functions using `BmeReading` prevent Arduino preprocessor declarations from preceding its type definition; HTTP telemetry now uses the ESP32 core's `HTTPClient::POST(String)` overload. React Router and React Router DOM were updated from 7.18.4 to 7.18.7, clearing the high-severity npm audit findings.
- CI actions (`checkout`, `setup-node`, `setup-python`, and `setup-arduino-cli`) are pinned to the exact immutable commit SHAs resolved by passing run #27. GitHub Actions run **#29** for commit `63c0388c34c49506f3ab9e1c5e73cef84b816747` passed all four jobs using those pins, including the ESP32 compile.
- GitHub Actions run for commit `20ba842a685123fbdff36f0a10e1118aa29645b5` passed all four jobs. The backend reported **94 passed**, including isolated PostgreSQL alert concurrency, migration upgrade/parity and rollback/re-upgrade/parity. Frontend, gateway, and pinned ESP32 compile jobs also passed.

## Acceptance boundaries

- The new `alembic check` workflow commands have not executed against PostgreSQL in this environment. The local PostgreSQL service is unavailable under the previously recorded sandbox restrictions. Migration 0007 therefore remains unverified against a running disposable database.
- TLS, proxy headers, cookies, production host/CORS policy, and Redis TLS requirements are configured and covered by tests, but there is no deployed HTTPS endpoint or proxy to validate.
- Backup/restore instructions exist and an older isolated rehearsal is recorded in Phase 0 evidence; a current backup/restore rehearsal, rollback exercise, retention review, and recovery-time objective are not verified here.
- Monitoring currently consists of application logs, request IDs, health/readiness endpoints, and the worker's error logging. External metrics, alert routing, dashboards, and on-call procedures remain unimplemented/unverified.
- End-to-end physical ESP32 → gateway → API → PostgreSQL behavior, serial disconnect/reconnect, and hardware acceptance remain physical checks.
- Workflow actions still use version tags such as `@v4`; immutable commit-SHA pinning and independent workflow supply-chain review remain open.
- Phase 9 acceptance items remain open, including applying migration 0007 and protocol/UI owner review. Phase 11 does not override those gates.

## Phase 11 status

Phase 11 remains **partial**. CI passes with immutable action pins, but deployment, restore, monitoring, live PostgreSQL environment checks, and physical workflow checks still need evidence before acceptance.

