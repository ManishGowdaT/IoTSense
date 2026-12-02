# Phase 9 Implementation Record

**Recorded:** 2 December 2026  
**Status:** Software implementation present; Phase 9 acceptance remains pending.

## Implemented

- Washroom history accepts explicit `live_hardware`, `simulation`, or `all` source selection. Results have stable ordering across tied observations and include source/quality denominators, accepted event counts, events with and without observations, and coverage percentage.
- Analytics reports the same observation denominators and event-observation coverage, so gaps and source composition are visible instead of being hidden by aggregates.
- Added protocol-linked human condition inspection records (`clean`, `moderate`, `dirty`) with inspected time, protocol version, and a reported blinding status. They are stored separately from sensor readings and cleaning confirmations. Creation is organization-scoped, role-gated, CSRF-protected, and audited. Listing is scoped and paginated.
- Inspection list/API responses expose only structured fields; free-text notes and evidence references are not returned to organization readers. Regression coverage verifies privacy filtering and the CSRF dependency rejects a missing token.
- Added a privacy-scoped research ZIP export for a maximum 31-day period. It has deterministic row ordering and ZIP metadata, source/quality labels, fixed CSV columns, optional explicit simulation inclusion, and a manifest containing the query scope, counts, CSV SHA-256, and format version. Sample data is excluded. Inspector IDs, notes, evidence references, and contact details are not exported.
- Frontend history controls expose source selection and denominators. Analytics offers the research bundle export. A separate inspection form labels these as human observations, not sensor-derived claims.
- Added migration `0007_research_inspections`.

## Verification

- Frontend and firmware contract tests: **42 passed, 0 failed** (`npm test -- --run`).
- Frontend TypeScript check and production Vite build: **passed** (`npm run build`).
- Backend suite: **92 passed, 1 skipped, 19 subtests passed** in 3.56 seconds using verbose uncaptured pytest output. Quiet/captured runs stalled in this Windows execution environment; the verbose run completed with all collected tests accounted for.
- Focused research tests after the privacy and CSRF regression additions: **4 passed**. Ruff check passed for `app/api/research.py` and `tests/test_research.py`.
- Alembic offline SQL generation: **passed through migration 0007**. This confirms migration rendering only; it does not confirm applying 0007 to PostgreSQL.
- GitHub Actions backend CI has since run `alembic upgrade head` on a fresh PostgreSQL service, checked schema parity, downgraded to `0003`, upgraded to head again, and checked parity again. The log confirms revisions `0006` and `0007` applied successfully. This passes the disposable PostgreSQL migration/parity gate without touching the user's database.
- Ruff: the new research module and its test pass; checks over all touched legacy files still report existing line-length and FastAPI dependency-default lint findings. No repository-wide lint pass is claimed.
- Physical hardware and real-field inspection workflow: **not verified in this software run**.

## Acceptance limits and risks

- `blinding_status` records the submitter's declared status. The application does not enforce that inspectors are blinded to sensor readings, nor does it qualify inspectors or validate a research protocol.
- Exports are reproducible for a fixed database state and request; later-added or changed underlying records can change a later export. The bundle contains a hash to identify its CSV contents, not a signed immutable archival guarantee.
- No immutable site/day split or held-out evaluation manifest is created here. Those belong to Phase 12 evaluation and must be defined before model comparison.
- Migration 0007 has not been applied to the user's live or development PostgreSQL instance. No database contents were reset or altered.
- Local PostgreSQL is not listening on `127.0.0.1:5432`; Service Control Manager access is denied, and an earlier attempt to bind the disposable cluster was denied by the execution environment. Since that environment has not changed, no server-start retry was made.

## Acceptance criteria remaining

1. **Disposable migration gate passed in GitHub Actions:** upgrade through 0007 and Alembic parity passed on a fresh PostgreSQL service. Any separate upgrade to a retained/local database still requires checking its current revision and taking a backup first.
2. Exercise the UI and role/tenant authorization against a running API and have the research owner approve the inspection protocol and privacy fields.
3. Validate the exported archive/hash with its intended research consumer; deterministic repeat export and CSV digest are covered by backend tests.
4. Define and freeze the site/day held-out split and manifest under Phase 12 before evaluation; do not infer results from current demonstration records.

Phase 9 is **not fully accepted** until these gates are completed.

