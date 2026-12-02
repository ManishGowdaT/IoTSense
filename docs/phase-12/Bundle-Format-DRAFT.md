# Phase 12 Reproducible Evaluation Bundle — Draft Format

**Status:** Draft packaging convention; not an approved protocol or completed evaluation.

When the protocol, model register, dependencies, and real held-out dataset are approved, create one immutable run directory outside source control unless the data owner explicitly approves publication. Start from [`templates/evaluation-manifest.template.json`](templates/evaluation-manifest.template.json) and replace `null`/empty fields only with verified values. A completed-run manifest must conform to [`templates/evaluation-manifest.schema.json`](templates/evaluation-manifest.schema.json), including `evaluation_status=completed`; the blank template is intentionally incomplete and does not conform. Never change source digests to make a package validate.

## Required run contents

1. `manifest.json` — completed copy of the template, including the exact source, protocol, model, split, code and environment hashes.
2. `protocol/` — approved version and approval evidence. Set `protocol.artifact_path` to the approved protocol file in this directory; omit personal or restricted details from any public copy.
3. `split/assignments.csv` — immutable group-to-partition mapping, saved before held-out labels are opened; its SHA-256 is in the manifest.
4. `predictions.csv` — one row per eligible evaluation unit and model, with record/group IDs, independent label, prediction or explicit unavailable reason, model/version, and source reference. Do not include private inspector notes/evidence or direct identifiers.
5. The manifest's `analysis.environment_lock_path` points to the captured dependency/environment lock. `metrics.json` and `report.md` contain metrics, uncertainty method, denominators, exclusions, model coverage, limitations and interpretation under the frozen plan.
6. `checksums.sha256` — hashes for every artifact in the bundle except the checksum file itself.

Keep raw exports, identity mappings, images and sensitive evidence in access-controlled research storage. A public result bundle may include only data approved for release; preserve the private source archive digest and access-controlled location in the restricted manifest copy.

Run the validator from `backend/` after installing its development dependencies:

```powershell
python -m pip install -e ".[dev]"
python -m scripts.validate_evaluation_bundle "C:\path\to\evaluation-run" --source-archive "C:\restricted\source-export.zip"
```

The source export remains outside the bundle and its digest is checked against the `--source-archive` file. The protocol and environment-lock paths are bundle-relative and are checked for path traversal and digest mismatch.

## Integrity and release checks

- Verify the source export hash and protocol hash before analysis.
- Confirm the split assignment hash predates held-out label access and matches the approved rule.
- Confirm M1–M4 source/configuration hashes match the frozen model register; if a model is unavailable, record that and its denominator rather than silently dropping it.
- Recompute artifact checksums and independently reproduce headline counts/metrics.
- Have the research owner approve the report and release scope.

The schema checks structure and required provenance fields only; it cannot prove that hashes match files, that labels are truly independent, that blinding occurred, or that the analysis is valid. Those checks require the documented integrity/review process. This format does not define model behavior, endpoints, metrics, split rules, sample sizes, or approval authority. Those must be resolved in the approved protocol and intake worksheet first.
