# Deepfake Lens

Standalone local-first media evidence review CLI and localhost workbench for
deepfake candidate signals, extracted from a former mixed workspace.

Source extraction baseline:

- Commit: `20f73448b64e40225e64d1f59f7a7b9e1eb0c245`
- Branch: `codex/deepfake-lens-cli-upload`

## Scope

This repository contains only the Deepfake Lens package, Deepfake Lens docs,
Deepfake-focused helper scripts, optional Deepfake training/export experiment
helpers, the Deepfake Lens sample fixture, and the Deepfake Lens CI workflow.

Excluded from the mixed source workspace:

- `.omo/`, `.omx/`, and local orchestration evidence
- generated `artifacts/`
- `docs/forensics/`
- `collector/`
- unrelated sample websites/apps
- unrelated JavaScript package metadata

## Review Boundary

Source review boundary: package code, docs, scripts, fixtures, experiments, and
workflow definitions are source by default. Local reports may cite ignored
`.omo` evidence paths when documenting a review, but those files are not source
unless a task explicitly scopes them in.

| Category | Examples | Reviewer treatment |
| --- | --- | --- |
| Source files | `deepfake_lens/**`, `docs/deepfake*.md`, `scripts/**`, `experiments/**`, `fixtures/deepfake-lens-sample/**`, `pyproject.toml`, `.github/workflows/deepfake-lens.yml` | Review as the implementation, tests, docs, fixtures, and CI definition. |
| Local evidence | `.omo/evidence/**`, `.omx/**` | Use as local QA traceability only. These paths are ignored by default and are not source unless a task explicitly scopes them in. |
| Generated artifacts | `artifacts/quality-gate/**`, report JSON/Markdown outputs | Treat as rerunnable quality-gate output. Cite exact paths when reviewing a run; do not treat generated reports as product source. |
| Local caches | `.venv/**`, `.ruff_cache/**`, `__pycache__/**`, `*.pyc` | Ignore as machine-local cache state. Do not delete or normalize them during review unless a task explicitly scopes cleanup. |

Current untracked extraction state is intentionally local. Do not stage, commit,
push, clean, reset, or ask a reviewer to commit `.omo`, `.omx`, cache, or
quality-gate output as part of this pilot review.

## Claim Boundary

Release decision: pilot.

Current operator-facing claim: local evidence-bound pilot only.

Do not describe this project as release-ready, ready for court use, externally
validated, or final-verdict tooling without new external evidence and a fresh
release review.

This pilot decision does not prove a file is fake, authentic, or ready for a
legal conclusion. Treat detector output as candidate signal and analysis output
that needs local command verification, hash/provenance review, and expert
interpretation before external use.

## Quick Checks

```sh
uv run python -m deepfake_lens --help
uv run python -c 'import deepfake_lens; print(hasattr(deepfake_lens, "scan_directory"))'
uv run --extra dev ruff check deepfake_lens scripts
uv run python -m unittest deepfake_lens.tests.test_core deepfake_lens.tests.test_cli_dod_commands_current
```

## Local Pilot Verification

For the current completeness uplift review, the rerunnable local evidence bundle is:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" python scripts/deepfake_completeness_bundle.py --folder fixtures/deepfake-lens-sample --out artifacts/quality-gate/completeness-uplift-20260627 --evidence-root .omo/evidence/deepfake-lens-completeness-uplift-20260627 --headed-browser
```

The bundle writes or verifies `quality-gate.json`, `web-smoke.json`,
`worktree-audit.json`, `claim-scan.txt`, headed `agbrowse` snapshots,
screenshots, console logs, layout JSON, and `cleanup-receipt.txt`. It exits
nonzero when a required artifact is missing or when port/browser residue remains
after cleanup.

This headed GUI command exists in the current QA script, but T9 remains the
task-owned evidence lane until its per-viewport artifacts are accepted. Treat
the command as rerunnable local QA, not as stronger detector or release
evidence.

The workbench states remain conservative: `candidate-unvalidated`,
`verification required`, `detector output requires expert review`,
`export draft`, and `report not court-ready until reviewed`. This improves
local reviewability and rerunnable QA; detector strength did not increase.
The first-screen decision flow is: Evidence source -> Media / video candidates
-> Candidate / suspicion signals -> Analysis status -> Verification status ->
Export draft -> Report review state.

The documentation gate is:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" python -m unittest deepfake_lens.tests.test_docs_wave13 deepfake_lens.tests.test_release_hygiene_task16
git status --short
```

Run the project forbidden-claim scan from the active task or quality bundle and
classify every hit before accepting docs/release wording.

The unittest command proves the review docs and release-hygiene checks still
load. The forbidden-claim scan is a triage step; each hit must be manually
classified as an allowed guardrail/policy reference or a positive overclaim. The
git status capture proves the review did not rely on staging or committing the
current untracked extraction state.
