# Phase 12 Implementation Record

**Status:** Evaluation preparation documented; field evaluation and Phase 12 acceptance remain pending.  
**Date:** 2 December 2026

## Work completed

- Reviewed the active Phase 0–12 roadmap, Phase 4 calibration record, Phase 5 scoring record, and Phase 9 inspection/export contract.
- Added `Field-Evaluation-Protocol-DRAFT.md` as a review aid. It defines provenance and leakage controls, reporting denominators, reproducibility artifacts, and decisions the research owner must approve before protocol freeze.
- Added `Evaluation-Intake-Worksheet.md` to capture those decisions consistently, including the M1–M4 register, independent label process, held-out split, metrics, data provenance, and release checklist. It contains no default research parameters or results.
- Added a draft reproducible bundle format and a machine-readable pending manifest template. It specifies artifact integrity and data-privacy handling without representing a run or inventing hashes/counts.
- Added a Draft 2020-12 JSON Schema that requires approval/provenance, defined M1–M4 versions, independent-label and pre-access split declarations, analysis identifiers, denominators, and artifact hashes for any completed-run manifest. The blank template intentionally fails the completed-run contract until real approved values exist.
- Added a Draft 2020-12 metrics-summary schema. The validator cross-checks the frozen metric names/endpoint, matched and per-model denominators, and coverage against the held-out prediction rows; metric formulas/values remain protocol-defined and are not recalculated by this packaging tool.
- Added `backend/scripts/validate_evaluation_bundle.py` to check completed manifest/schema conformance, bundle-relative file safety, model/protocol/split/environment/artifact hashes, checksum-list coverage, source-export SHA/CSV manifest consistency, and reject simulator/sample tags or missing raw physical/independent label records. It cross-checks prediction rows against held-out groups, source sensor/inspection IDs, model revisions, labels, and score denominators. It does not verify declared approval, true physical origin, actual assessor blinding, sensor validity, protocol-defined matching windows, or statistical correctness.
- Hardened malformed-package handling with exact export/prediction/split CSV headers, duplicate-ID checks, source-label joins, time-window checks, explicit unavailable reasons, all-model-per-unit coverage, ZIP/CSV/file-count bounds, and safer path/error handling.
- Fixed source-export ZIP handling so `manifest.json` is read while the archive is still open; otherwise valid evaluation exports failed after archive closure. This is a code correction only; no real evaluation bundle was available for end-to-end validation.
- Updated the phase crosswalk and active roadmap to identify Phase 12 as started for preparation, while clearly retaining the acceptance gate as pending.

## Evidence and blockers

- No eligible real, independently labeled, held-out field dataset or completed approved protocol execution was found in the reviewed records.
- The active roadmap defines the historic M2 comparator, but does not specify M1, M3, or M4. It also does not freeze the label rubric, matching window, split assignment, endpoints, statistical method, or minimum denominators. Those are research-owner decisions and are not invented here.
- Phase 4 has no approved site calibration; Phase 5 paper-fusion remains gated; Phase 9 migration 0007 and protocol/privacy/live workflow gates are still open; Phase 11 CI/deployment/physical workflow gates also remain open. These dependencies prevent a valid Phase 12 acceptance claim.
- No data was loaded, split, scored, modified, or exported in this work. No field measurements or performance metrics are claimed.

## Verification

- Both Draft 2020-12 schemas passed meta-validation after installing the already-declared `jsonschema` package into the ignored backend virtual environment; the blank manifest correctly failed completed-run validation with 49 incomplete-field errors. The reusable `--check-contract` command was added. Python syntax compilation, JSON parsing, and focused Ruff checks passed. No evaluation bundle was validated because no approved protocol or eligible real dataset is available.
- No database or live API was changed. No metric was calculated and no test fixture was presented as field data.

## Acceptance status

**Phase 12 is not accepted.** The draft requires owner review and approval, exact M1–M4 definitions, frozen evaluation rules, accepted dependencies, and a real held-out dataset with independent labels. Once those gates pass, run the bundle validator, execute the protocol, and save the reproducible evaluation bundle before declaring handover complete.

## Final software-gate update (22 December 2026)

- Backend suite: **151 passed, 2 skipped, 19 subtests passed**. The skipped checks require disposable PostgreSQL concurrency and Redis integration services, so their local gates remain pending.
- Frontend and firmware-contract suite: **48 passed**. Frontend TypeScript check and Vite production build passed.
- Gateway suite after Phase 11 recovery changes: **24 passed**. Gateway undefined-name lint checks passed. Full Ruff still reports five pre-existing findings in unchanged gateway code/tests.
- Firmware contract suite alone: **13 passed**.
- Attempted compile of the actual `firmware/esp32/IoTSenseLive.ino` using installed ESP32 core 3.3.12 and Arduino CLI 1.5.1. Compilation was blocked while launching `xtensa-esp32-elf-g++.exe` with Windows **Illegal System DLL Relocation**. No Windows DLL, registry, security, Arduino core, or toolchain files were modified. The CI compile record is historical and does not establish this local attempt as successful.
- No database migration, live provider fetch, authenticated API-to-database run, hardware upload, sensor test, or field evaluation was performed in this final gate.

### CI findings and remediation

The pushed CI run [#54](https://github.com/ManishGowdaT/IoTSense/actions/runs/51073647110) compiled the ESP32 firmware successfully and passed gateway tests. It also confirmed two defects that the earlier local checks had not covered:

- PostgreSQL rejected migration revision `0008_facility_environment_observations` because the identifier exceeded Alembic's default `alembic_version.version_num` width of 32 characters. The revision identifier is now `0008_facility_env`. Its migration filename and schema change remain unchanged. No existing database was upgraded or rewritten during this correction.
- `npm audit` found critical Vite 6.4.5 and moderate semver 6.3.1 advisories. `npm audit fix` updated the lockfile to Vite 6.4.6 and semver 6.3.2 without changing `package.json` or the declared major-version ranges. Local frontend tests and build passed after the update. Local audit verification could not contact `registry.npmjs.org` due DNS/network restrictions, so CI must confirm the audit result.

Run #54's PostgreSQL failure occurred at `alembic upgrade head`; its backend tests and Ruff step had passed. A new CI run is required to verify the shortened revision and updated lockfile together.

CI run [#55](https://github.com/ManishGowdaT/IoTSense/actions/runs/51074664950), for commit `a396f0b630540307436b31573fb6ce67e3b4c1d4`, completed successfully across all four jobs. This verified frontend tests, production build and `npm audit`; backend tests, Ruff, PostgreSQL migration upgrade/parity and rollback/re-upgrade/parity, and dependency audit; gateway tests/audit and firmware contracts; and ESP32 compilation using the workflow-pinned toolchain. The local Windows compiler-launch issue remains environment-specific. It does not block the verified CI firmware compile.

## Remaining acceptance checklist

1. The pinned firmware compile passed in CI runs #54 and #55. The local Arduino CLI still fails with the DLL relocation error. Leave Windows system DLLs and security settings untouched. A clean CI compile is the verified firmware build path.
2. Disposable PostgreSQL/Redis CI tests and migration upgrade/parity/rollback/re-upgrade checks passed in run #55. The intended local database revision remains unverified. Check it without resetting existing data before applying any migration locally.
3. Start the authenticated API and gateway with the retained outbox. Confirm a fresh ESP32 event is persisted and visible, then cause a temporary API outage and verify ordered replay after recovery.
4. Physically disconnect/reconnect USB and confirm the gateway reopens the configured COM port while queued telemetry remains intact. Confirm Arduino Serial Monitor and the browser release the port before gateway testing.
5. Verify the MQ analog divider output is within ESP32 ADC limits and inspect real MQ values. Keep BME680 disabled/unavailable unless its identity, environmental readings, and gas-valid/heater-stable behavior are physically verified.
6. Confirm external Open-Meteo values remain explicitly modeled outdoor facility context and do not enter BME680 fields, indoor readings, local score evidence, operational alerts, or cleaning proof.
7. Obtain research-owner approval for the evaluation protocol, model definitions, independent labels, split, metrics, and minimum denominators. Validate only a real eligible held-out evaluation bundle before claiming performance.

Phase 12 remains **not accepted**. The complete CI software gate passes. Live API/provider operation, authenticated API-to-database workflow, physical hardware/serial checks, and research-owner protocol approval with eligible evaluation data remain open.

