# IoTSense Phase 7 Progress — Release Hardening

## Implemented

- Added GitHub Actions CI for frontend tests/build and npm advisory audit, backend tests/Ruff/import checks and pip advisory audit, gateway tests, firmware contract tests, pinned ESP32 core/library compilation, and disposable PostgreSQL migration and Redis rate-limit integration checks.
- Added production configuration checks: secure cookies, explicit HTTPS CORS origins, explicit allowed hosts, and PostgreSQL credentials that are not the Compose example password.
- Added shared login throttling using an authenticated Redis TLS store in production. The counter update is atomic across workers; login fails closed with `503` if Redis is unavailable, while local development retains its in-process limiter.
- Enabled production host filtering and response headers for content-type sniffing, framing, referrer leakage, API caching, and HSTS.
- Added a release runbook covering secrets, TLS/reverse proxy, role access checks, isolated backup restore rehearsal, live hardware soak and reconnect, incident/task persistence, analytics reconciliation, and accessibility.
- Hardened the backup/restore rehearsal with explicit source and isolated restore endpoints, uniquely named fresh targets, archive listing and SHA-256 evidence, `--exit-on-error`, and post-restore schema/table checks. It does not drop or overwrite a database.

## Local verification

- Backend: `37 passed, 1 skipped` (the real Redis integration test is CI-only because no local Redis service is available); Ruff import/undefined-name checks passed; Python compilation passed.
- Frontend: `13 passed`; TypeScript and Vite production build passed.
- Gateway: `14 passed`.
- Firmware contract tests: `5 passed`.
- `git diff --check` passed.

## Not verified / deployment blockers

- Docker, Arduino CLI and a physical ESP32 were unavailable in this local session. PostgreSQL migration round-trip and firmware compilation are configured for CI but have not been run here.
- Hardware soak, disconnect/reconnect, role testing against a migrated PostgreSQL instance, backup restore, production TLS/proxy behavior, and accessibility-tool review require a deployment/hardware environment.
- CI includes a Redis service for the shared-counter integration test. A real production Redis/TLS deployment and its recovery/monitoring policy have not been exercised locally.
- Edge/network rate limits, trusted reverse-proxy IP configuration, observability/alerting and an external backup restore rehearsal remain deployment blockers. The restore instructions were reviewed but not executed because the Docker engine and an isolated PostgreSQL service are unavailable. No public deployment was attempted.
