# Extraction Provenance

This folder is a standalone Deepfake Lens extraction from the former mixed source workspace:

- Source branch: `codex/deepfake-lens-cli-upload`
- Source commit: `20f73448b64e40225e64d1f59f7a7b9e1eb0c245`
- Target: standalone repository root

Included:

- `deepfake_lens/**`
- `docs/deepfake*.md`
- `fixtures/deepfake-lens-sample/**`
- `experiments/**`
- Deepfake Lens helper scripts under `scripts/`
- `.github/workflows/deepfake-lens.yml`
- Python project metadata

Excluded:

- `.omo/**` and `.omx/**`
- generated `artifacts/**`
- `docs/forensics/**`
- `collector/**`
- unrelated sample websites and apps
- unrelated JavaScript package metadata

Source review boundary: extracted source is the package, docs, scripts,
fixtures, experiments, workflow definitions, and Python project metadata listed
above. Local evidence (`.omo/`, `.omx/`), cache directories (`.venv/`,
`.ruff_cache/`, `__pycache__/`), bytecode (`*.pyc`), and generated quality-gate
output (`artifacts/quality-gate/`) remain ignored by default. Local reports can
cite `.omo` evidence paths without treating those files as source.

Claim boundary remains pilot-only: L3 image-lane calibrated pilot only.

## Reviewer Boundary Table

| Category | Paths | Boundary |
| --- | --- | --- |
| Extracted source | `deepfake_lens/**`, `docs/deepfake*.md`, `scripts/**`, `experiments/**`, `fixtures/deepfake-lens-sample/**`, `pyproject.toml`, `.github/workflows/deepfake-lens.yml` | Review as the standalone project source. |
| Local evidence | `.omo/evidence/**`, `.omx/**` | Review as local proof for a specific run. These files are ignored by default and are not part of the extracted source set. |
| Generated artifacts | `artifacts/quality-gate/**` and derived report outputs | Review as rerunnable outputs from quality gates, web smoke, claim scans, or readiness checks. |
| Local caches | `.venv/**`, `.ruff_cache/**`, `__pycache__/**`, `*.pyc` | Ignore as machine-local state; do not delete or commit them as part of extraction review. |

Do not stage, commit, push, clean, reset, or ask a reviewer to commit the current
untracked extraction state. If a review needs local evidence, cite the exact
ignored `.omo/evidence/...` artifact path in the report and keep source changes
separate from generated evidence.

## Pilot Review Checks

Use these local commands to verify the current documentation and extraction
boundary:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" python -m unittest deepfake_lens.tests.test_docs_wave13 deepfake_lens.tests.test_release_hygiene_task16
rg -n "production-ready|court-certified|forensically proven|guaranteed integrity|automated court-grade|fully verified|deepfake proven|fake confirmed|authentic confirmed|legally admissible|commercial-grade|external-verification-supported|L4|L4\\.5|법적 확정|딥페이크 확정|진위 확정" README.md EXTRACTION.md docs || true
git status --short
```

Passing docs tests prove the review docs still meet the current pilot hygiene
checks. The scan must be classified manually because allowed guardrails include
"do not claim" wording and policy references to blocked higher levels. `git
status --short` is part of the review record; it is not an instruction to stage
or commit untracked evidence.
