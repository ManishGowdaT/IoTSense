# Phase 9 Implementation Record

**Recorded:** 2 December 2026  
**Status:** Software implementation present; Phase 9 acceptance remains pending.

## Implemented

- Washroom history accepts explicit `live_hardware`, `simulation`, or `all` source selection. Results have stable ordering across tied observations and include source/quality denominators, accepted event counts, events with and without observations, and coverage percentage.
- Analytics reports the same observation denominators and event-observation coverage, so gaps and source composition are visible instead of being hidden by aggregates.
- Added protocol-linked human condition inspection records (`clean`, `moderate`, `dirty`) with inspected time, protocol version, and a reported blinding status. They are stored separately from sensor readings and cleaning confirmations. Creation is organization-scoped, role-gated, CSRF-protected, and audited. Listing is scoped and paginated.
- Added a privacy-scoped research ZIP export for a maximum 31-day period. It has deterministic row ordering and ZIP metadata, source/quality labels, fixed CSV columns, optional explicit simulation inclusion, and a manifest containing the query scope, counts, CSV SHA-256, and format version. Sample data is excluded. Inspector IDs, notes, evidence references, and contact details are not exported.
- Frontend history controls expose source selection and denominators. Analytics offers the research bundle export. A separate inspection form labels these as human observations, not sensor-derived claims.
- Added migration `0007_research_inspections`.

## Verification

- Frontend and firmware contract tests: **42 passed, 0 failed** (`npm test -- --run`).
- Frontend TypeScript check and production Vite build: **passed** (`npm run build`).
- Focused backend history, analytics, and research tests: **18 passed** in the initial focused run; after the final dependency-signature cleanup, the isolated research tests passed **3/3**. A later grouped rerun stalled after four test progress markers and was interrupted without a summary, so a repeatable final grouped result is still outstanding.
- Alembic offline SQL generation: **passed through migration 0007**. This confirms migration rendering only; it does not confirm applying 0007 to PostgreSQL.
- Full backend suite: **not verified**. The bounded run exceeded 35 seconds and returned no test summary. It was not rerun.
- Ruff: check reported lint errors across touched files (including existing long lines and FastAPI dependency defaults); no repository-wide lint pass is claimed.
- Physical hardware and real-field inspection workflow: **not verified in this software run**.

## Acceptance limits and risks

- `blinding_status` records the submitter's declared status. The application does not enforce that inspectors are blinded to sensor readings, nor does it qualify inspectors or validate a research protocol.
- Exports are reproducible for a fixed database state and request; later-added or changed underlying records can change a later export. The bundle contains a hash to identify its CSV contents, not a signed immutable archival guarantee.
- No immutable site/day split or held-out evaluation manifest is created here. Those belong to Phase 12 evaluation and must be defined before model comparison.
- Migration 0007 has not been applied to the user's live or development PostgreSQL instance in this run. No database contents were reset or altered.

## Acceptance criteria remaining

1. Apply migration 0007 to a disposable PostgreSQL database and verify upgrade/parity without touching retained application data.
2. Complete the full backend suite in an environment where it returns within the bounded execution window; resolve any confirmed failure.
3. Exercise role/tenant/CSRF behavior and pagination through the running API, and review the inspection protocol and privacy fields with the research owner.
4. Verify export repeatability against a fixed database snapshot and confirm its manifest/hash with a consumer.
5. Define and freeze the site/day held-out split and manifest under Phase 12 before evaluation; do not infer results from current demonstration records.

Phase 9 is **not fully accepted** until these gates are completed.
