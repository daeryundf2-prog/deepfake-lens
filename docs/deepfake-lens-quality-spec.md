# Deepfake Lens Quality Gate Spec

This is the working specification for keeping Deepfake Lens importable, locally verifiable, and honest about static-analysis coverage. It turns the 2026-05-29 cleanup pass into a repeatable gate instead of a one-off artifact.

## Goals

- Keep all first-party Python modules importable without optional detector dependencies.
- Remove confirmed unused imports and local variables before they become stale compatibility surfaces.
- Keep local verification dependency-light while using a narrow permanent Ruff lint gate.
- Record known verification gaps instead of hiding them behind a green status.
- Keep Deepfake Lens detector checks separate from any external workspace release gates.
- Keep local web UI smoke coverage tied to the same server code path used by the CLI.

## Non-Goals

- Do not expand the lint rule set beyond unused imports, undefined names, and unused locals without a separate noise review.
- Do not treat generated assets, vendored code, `third_party/`, or unrelated sample apps as first-party lint targets.
- Do not rename package metadata just to satisfy an unrelated release gate.
- Do not convert optional runtime dependencies such as ONNX Runtime, PyTorch, transformers, or external detector repositories into required lint/test dependencies.

## Required Scope

The static hygiene gate covers:

- `deepfake_lens/**/*.py`
- `scripts/**/*.py`
- relevant docs under `docs/`
- relevant CI definitions under `.github/workflows/`

Excluded by default:

- `third_party/**`
- generated reports and build output
- previous public-data artifact dumps unless the task is explicitly about those artifacts

Source, evidence, and cache boundary:

- Treat package code, scripts, relevant docs, fixtures, experiments, and workflow definitions as source review inputs.
- Treat `.omo/`, `.omx/`, `.venv/`, `.ruff_cache/`, `__pycache__/`, `*.pyc`, and `artifacts/quality-gate/` as local evidence, generated output, or cache state that is ignored by default.
- Local quality reports may cite ignored `.omo` evidence paths for review traceability, but those paths are not source unless a task explicitly scopes them in.

| Category | Examples | Quality-gate handling |
| --- | --- | --- |
| Source files | `deepfake_lens/**`, `scripts/**`, `docs/deepfake*.md`, `experiments/**`, `fixtures/deepfake-lens-sample/**`, `.github/workflows/deepfake-lens.yml` | Run the relevant unit, lint, smoke, and docs checks against these paths. |
| Local evidence | `.omo/evidence/**`, `.omx/**` | Keep as run-specific proof. Cite exact artifact paths, but do not count them as source inputs. |
| Generated quality output | `artifacts/quality-gate/**`, derived scan/readiness/report files | Require commands that can rerun or verify these outputs. Do not treat their presence alone as success. |
| Local caches | `.venv/**`, `.ruff_cache/**`, `__pycache__/**`, `*.pyc` | Ignore as local cache state unless a cleanup task explicitly scopes them. |

For the current untracked extraction state, do not stage, commit, push, clean,
reset, or ask a reviewer to commit ignored evidence, generated artifacts, or
caches. Review source diffs separately from local proof artifacts.

Pilot completeness checks for documentation review:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" python scripts/deepfake_completeness_bundle.py --folder fixtures/deepfake-lens-sample --out artifacts/quality-gate/completeness-uplift-20260627 --evidence-root .omo/evidence/deepfake-lens-completeness-uplift-20260627 --headed-browser
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" python -m unittest deepfake_lens.tests.test_docs_wave13 deepfake_lens.tests.test_release_hygiene_task16
Run the project forbidden-claim scan from the active task or quality bundle and
classify every hit before accepting docs/release wording.
git status --short
```

The bundle must write `quality-gate.json`, `web-smoke.json`,
`worktree-audit.json`, `claim-scan.txt`, headed browser evidence for 375/768/1280
widths, and `cleanup-receipt.txt`. It must fail if required artifacts are
missing, port 8765 remains bound, CDP/browser-agent residue remains, or the
workbench no longer shows candidate-unvalidated media, verification required
state, detector output requires expert review, export draft, and
report not court-ready until reviewed.

These checks prove only local pilot reviewability: docs tests load the current
operator and release-hygiene expectations, the claim scan must be manually
classified, and `git status --short` records dirty worktree context without
authorizing a stage or commit. Detector strength did not increase from this
bundle; it is QA evidence, not detector evidence.

## Baseline Tool Discovery

Before adding or changing tooling, record what is locally available:

```sh
for t in ruff flake8 pyflakes pylint mypy pyright vulture bandit isort black eslint tsc; do
  if command -v "$t" >/dev/null 2>&1; then printf '%s %s\n' "$t" "$(command -v "$t")"; fi
done
find . -path './.git' -prune -o -path './third_party' -prune -o \( -name tsconfig.json -o -name package.json -o -name '.eslintrc*' \) -print
```

Current baseline after the 2026-05-29 closure pass:

- `ruff>=0.8` is the permanent static lint gate in the `dev` extra.
- The active Ruff rules are intentionally narrow: `F401`, `F821`, and `F841`.
- `black` remains a dev formatter.
- `tsc` may exist on a developer machine, but no first-party TypeScript source or project config is in scope.

## Cleanup Stage

Run this stage after tool discovery and before required checks. Its purpose is to make the diff small, intentional, and reviewable before verification starts.

1. Freeze the target scope from the latest user request and current git state.
2. Ignore unrelated dirty files, generated public-data dumps, build output, and sample projects unless they are explicitly in scope.
3. Remove confirmed unused imports, unreachable helper functions, stale local variables, and obsolete documentation references.
4. Keep public reexports, optional dependency probes, and fail-closed adapter branches unless a caller/search/test review proves they are dead.
5. Re-run the static/import scan immediately after cleanup so the required checks start from a zero-known-finding state.
6. Record every skipped candidate as a false positive or known gap in the quality-gate artifact.

## Required Checks

Run these checks after import/static cleanup:

```sh
python scripts/quality_gate.py --scope deepfake --require-ruff \
  --security-out artifacts/security-check-static-cleanup-YYYYMMDD.json \
  --json-out artifacts/quality-gate/deepfake-quality-gate-YYYYMMDD.json \
  --worktree-out artifacts/quality-gate/worktree-audit-YYYYMMDD.json
python scripts/web_smoke.py --folder fixtures/deepfake-lens-sample \
  --out artifacts/quality-gate/web-smoke-YYYYMMDD.json
git diff --check
git diff --cached --check
```

Run `scripts/web_smoke.py` only when a local sample folder exists or the task
explicitly adds one. Do not treat missing sample media as a detector-strength
signal.

`scripts/quality_gate.py` runs compile checks, Ruff, non-test import sweeps, relevant unit tests, optional Deepfake Lens security output, diff hygiene, and a non-failing worktree residue audit. The audit exists to make unrelated dirty files visible without staging or reverting user work.

Ruff now replaces the temporary AST unused-import scan. Public reexports, optional dependency probes, and fail-closed adapters still need manual review before deletion, even when Ruff is green.

For Deepfake Lens claim-strength changes, the quality pass must also verify that `claim_policy` outputs include `claim_strength`, ordinary reports do not use affirmative certainty conclusions, safe negative disclaimers remain allowed, and any stronger lane wording is backed by SHA-256-pinned eval or holdout artifacts under `artifacts/claim-strength/`.

## Web Smoke Stage

The local web app must have at least one real HTTP smoke test before a UI or server change is called complete. The smoke test must:

- bind only to the supported IPv4 loopback hosts, `127.0.0.1` or `localhost`
- reject IPv6 loopback and LAN hosts with `local_only_required`; there is no LAN override
- always reject `0.0.0.0` with a local-only error such as `local_only_required`; no override is supported
- serve the index page through `build_server`
- call `/api/schema`, then POST JSON to `/api/scan` with `X-Deepfake-Lens-Token`
- verify GET mutation endpoints return a method error and unsafe absolute paths return stable JSON errors
- write a JSON artifact when run in CI or release verification

Privacy checks for Deepfake Lens must preserve the same local-first boundary as the CLI docs: scan/report/benchmark/web review do not upload source media, localhost web serving is the only default network listener, and outbound network use is limited to explicitly named fetch/install/update commands or opt-in source verification. Reproducibility and release-shareable packages should store hashes, commands, and report artifacts, not original media, unless a user explicitly adds those originals outside the default workflow.

## Impact Review Checklist

Before changing code or docs, check whether the cleanup affects:

- Public package exports in `deepfake_lens.__all__`
- CLI command imports in `deepfake_lens/cli.py`
- Optional model adapter behavior and fail-closed paths
- Test fixtures that intentionally exercise missing optional dependencies
- CI path filters for any new spec or workflow-critical docs
- Security/local-first claims in `deepfake_lens security`
- User-facing docs in `docs/deepfake-lens-cli.md`
- Claim language in `docs/deepfake-lens-trust-strategy.md`
- Local web server behavior in `deepfake_lens/webapp.py`
- Packaging boundaries for the standalone `deepfake-lens` console entry point

## Packaging Boundary

The repository is distributed as the standalone `deepfake-lens` Python project.
Release discipline tests must assert:

- `pyproject.toml` project name: `deepfake-lens`
- `deepfake-lens` entry point: `deepfake_lens.cli:main`
- included packages: `deepfake_lens*`

Do not add other workspace packages unless the repository is intentionally
merged again.

## Model And Data Claimability

Static gates prove the tool imports and runs; they do not prove detector strength. Before claiming a model/profile as operational, attach:

- `dataset-validate` JSON with `status=pass`, `split_leakage_status=pass`, license/citation coverage, SHA-256 records, and `claim_ceiling`
- checkpoint or command availability evidence
- license and checksum/provenance record
- held-out benchmark report with false-positive and false-negative rates, AP/AUROC, dataset citations, supported generator families, row-level claim ceiling, and hard-example SHA-256 rows
- generator-family support matrix showing passes and misses
- source-attribution/open-set rejection evidence when naming a specific generator

Source attribution has a hard claim boundary. Pixel-only source attribution may expose source candidates as `source_hint`, but closed-set `source_attribution` wording requires `heldout_claim_gate.source_attribution_allowed=true` from a non-overlapping source-eval artifact. That gate requires at least two AI source classes plus `real-camera`, unknown/open-set behavior, calibration metrics, and a passing robustness transform report. If `heldout_claim_gate` is missing or lists blockers, exact generator wording remains blocked even when source top-1 metrics look strong.

Provenance verification has a separate L5 boundary. C2PA/Content Credentials or provider watermark claims require a local official verifier command result, or an imported sidecar that includes auditable raw verifier hashes from such a command. Passive metadata, unsigned sidecars, copied JSON, and SynthID text markers are `present_unverified` at most. C2PA absence and negative/missing SynthID results are never human-origin proof; they only mean that this provider-scoped verifier did not produce positive local evidence.

Optional model adapters must fail closed before their scores can appear in claim evidence. Missing dependencies, missing checkpoints, timeouts, malformed external output, checksum mismatch, and license-gated profiles must emit `available=false`, `score=0`, `confidence="unavailable"`, `failure_code`, `detail`, `limitations`, and `claim_ceiling="unsupported"`. Treat these as absent model evidence, not as a negative AI result.

Audio evidence has a separate claim boundary: default local scanning must not require PyTorch or a gated detector, and missing optional audio model dependencies are unsupported profile evidence. Audio analysis and audio benchmark artifacts must expose `claim_ceiling`, `sample_counts`, codec/sample-rate notes, taxonomy classes, threshold operating points, AP/AUROC when available, and EER/spoof metrics when both positive and negative labels exist. Audio L3 wording still requires at least 100 positive and 100 negative held-out samples plus calibrated false-positive-threshold evidence; smaller audio fixtures stay `sample-only`.

Dataset manifests used for benchmark claims must include `media_type`, `label`, `split`, `sha256`, `source_dataset`, `license`, and `citation_url`; positive AI/spoof rows also need `source_label`. Lane-specific benchmark wording requires at least 100 positive and 100 negative held-out samples per modality. Stronger operational wording requires at least 500 positive and 500 negative held-out samples per modality plus independent review. Smaller fallback manifests stay `sample-only`.

Benchmarks run with `--validate-manifest` must attach the validation result to the benchmark artifact. If validation passes but the manifest claim ceiling is `sample-only`, `not-claimable`, or `unsupported`, benchmark rows remain smoke evidence and cannot lift release wording above the manifest ceiling. The `heldout`, `holdout`, and `held-out` split spellings are equivalent for filtering, but split leakage checks still use canonical train/calibration/held-out/regression boundaries.

Audio and video profile packs remain scaffold-level until the same evidence exists for their media type.

Video evidence has an extra claim boundary: frame extraction, frame-folder fallback, or temporal consistency alone is frame triage unless the report proves adequate sampling coverage. Existing-frame-directory inputs must emit `input_mode="existing_frame_directory"`, `sampling_policy.strategy="existing_frame_directory"`, `claim_ceiling="sample-only"`, top-frame hashes, and limitations explaining that unsampled original-video ranges are not covered. Known AI/spoof video rows that fall below threshold must remain visible as missed evidence, for example `evidence_class="known_ai_below_threshold"`, rather than being described as real-video proof.

## Documentation Requirements

Every static cleanup pass should leave a short artifact under `artifacts/quality-gate/` with:

- tool discovery result
- files changed
- unused imports/locals removed
- checks run and pass/fail status
- known failures that were intentionally not fixed
- local web smoke result or reason it was skipped
- worktree residue audit, especially when unrelated artifacts are present

If the cleanup changes accepted commands, quality policy, CI coverage, or claim boundaries, update `docs/deepfake-lens-cli.md` or `docs/deepfake-lens-trust-strategy.md` in the same change.

## Upgrade Path

The first permanent lint tool is now adopted. Future upgrades should follow this order:

1. Keep Ruff narrow and green in CI.
2. Add more Ruff rules only after a local noise report is reviewed.
3. Stage `basedpyright` by explicit scopes instead of repo-wide suppression. Current first gate is:

   ```sh
   PYTHONDONTWRITEBYTECODE=1 basedpyright deepfake_lens/audio.py deepfake_lens/model_adapter.py deepfake_lens/model_registry.py deepfake_lens/claims.py deepfake_lens/release.py deepfake_lens/cli.py scripts/quality_gate.py --level error --outputjson
   ```

   This critical scope must keep `errorCount=0`. Any broader `basedpyright deepfake_lens scripts --level error --outputjson` result should be recorded as a local quality-gate artifact and reduced file group by file group.
4. Keep generated artifacts and `third_party/**` excluded from lint by default.
