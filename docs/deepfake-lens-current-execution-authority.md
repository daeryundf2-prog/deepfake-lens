# Deepfake Lens Current Execution Authority

This document states the current operator-facing execution boundary for the
local pilot. It is intentionally conservative: detector output is a candidate
signal, and external use requires separate review, provenance checks, and
artifact handling.

Current public validation supports only local pilot review wording.

Release decision: pilot.

Current operator-facing claim: local evidence-bound pilot only. The pilot does
not confirm that media is fake, authentic, ready for a legal conclusion, or
externally verified. Operators must keep detector output candidate-unvalidated
until source hashes, provenance signals, claim-policy output, and expert review
are recorded.

## Reviewability Boundary

| Category | Examples | Operator/reviewer action |
| --- | --- | --- |
| Source files | `deepfake_lens/**`, `docs/deepfake*.md`, `scripts/**`, `experiments/**`, `fixtures/deepfake-lens-sample/**`, `.github/workflows/deepfake-lens.yml` | Review and test as the active project source. |
| Local evidence | `.omo/evidence/**`, `.omx/**` | Cite exact paths as local run evidence; do not treat them as source. |
| Generated artifacts | `artifacts/quality-gate/**`, scan/readiness/report JSON or Markdown | Verify through rerunnable commands and manual classification, not presence alone. |
| Local caches | `.venv/**`, `.ruff_cache/**`, `__pycache__/**`, `*.pyc` | Ignore as local machine state unless a cleanup task explicitly scopes them. |

Do not stage, commit, push, clean, reset, or ask a reviewer to commit current
untracked extraction state. Local evidence can be named in a review package
without making ignored artifacts part of the source boundary.

## Bounded Commands

- bounded public image command: run the documented fixture image scan and keep
  the output JSON plus SHA-256 artifact references.
- bounded public video command: run only bounded extraction and frame/clip
  sample checks until held-out video lane metrics exist.
- bounded public audio command: run only bounded audio sample checks until
  spoof and bona fide held-out counts meet the documented lane gate.
- bounded provenance command: treat C2PA, SynthID, watermark, and sidecar
  output as positive evidence only when present and separately verified.
- bounded claim-policy command: run `python -m deepfake_lens claim-policy
  --scan-json <scan.json>` before wording any lane-level claim.
- bounded readiness command: run `python -m deepfake_lens readiness
  --release-json <release.json>` as a local readiness artifact, not as broad
  release proof.
- bounded failure-loop command: use failure-loop output to document misses,
  retests, and blockers without promoting detector strength.

## Local Verification Commands

Run these commands for the current documentation/reviewability gate:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" python -m unittest deepfake_lens.tests.test_docs_wave13 deepfake_lens.tests.test_release_hygiene_task16
Run the project forbidden-claim scan from the active task or quality bundle and
classify every hit before accepting docs/release wording.
git status --short
```

Passing docs tests prove the operator and release-hygiene docs still satisfy the
pilot checks. The claim scan is not self-classifying; each hit must be marked as
an allowed guardrail/policy/test reference or a failure. `git status --short`
records the dirty worktree for review and is not a request to stage or commit.

## Claim Ceiling By Level

- sample-only can claim: the local pipeline executed on bounded samples.
- sample-only cannot claim: broad detector reliability or production accuracy.
- L2 can claim: calibrated local triage for the documented artifact set.
- L2 cannot claim: public-dataset generalization.
- benchmark-backed local evidence can support lane-specific suspicion with
  hash-backed artifacts.
- benchmark-backed local evidence cannot support product-wide detection or legal
  certainty without separate provenance/source gates and expert review.

## Operator Notes

Keep media marked as candidate-unvalidated until source, hash, and provenance
review are complete. Exported reports remain draft review artifacts until an
expert records the review basis and claim-policy result.

Intentional blockers remain: production/court/commercial claims need higher
external evidence gates, source attribution needs the separate held-out/open-set
gate, provenance needs verified official verifier output, and audio/video lanes
remain bounded by their documented sample and coverage limits.
