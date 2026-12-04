# Deepfake Lens Operator Guide

Deepfake Lens is a local-first screening tool for authorized media triage. It is not a legal certainty engine and it must not be described as confirming the exact generator unless the evidence artifact explicitly supports that claim level.

metadata-stripped media depends on pixel/model performance. When EXIF, container metadata, C2PA, SynthID, or source hints are absent, the report must say that the decision depends on calibrated detector lanes and their measured false-positive/false-negative limits.

C2PA/SynthID are positive provenance signals only when present and verified by an official or operator-supplied local verifier artifact. Absence of provenance is not proof that media is camera-original or human-made.

## Standard Run

1. Prepare an authorized folder under local storage.
2. Run a bounded scan:

```bash
python -m deepfake_lens scan fixtures/deepfake-lens-sample --recursive --resume --checkpoint-every 1 --json-out artifacts/scan.json --mixed-json-out artifacts/mixed.json --format json
```

3. Package a case report:

```bash
python -m deepfake_lens report --scan-json artifacts/scan.json --out artifacts/case-report.json --md-out artifacts/case-report.md --html-out artifacts/case-report.html --artifact-root artifacts/case-report --redact-paths --no-extract-videos
```

4. Review unsupported rows before making an operational statement.
5. Attach `artifacts/claim-policy.json` when the output will be used outside the lab.

## Claim and Readiness Run

Generate claim wording from evidence, then regenerate release/readiness from the same artifact set:

```bash
python -m deepfake_lens claim-policy --scan-json artifacts/scan.json --eval-json artifacts/holdout-eval.json --holdout-report artifacts/holdout-report.json --source-eval artifacts/source-attribution-eval.json --model-card artifacts/model-card.json --benchmark artifacts/benchmark.json --out artifacts/claim-policy.json --md-out artifacts/claim-policy.md --claim-strength-out artifacts/claim-strength.json --claim-artifact-dir artifacts/claim-strength
python -m deepfake_lens release --out artifacts/release-check.json --pipx-check-out artifacts/pipx-check.json --bundle-dir artifacts/release-bundle
python -m deepfake_lens readiness --release-json artifacts/release-check.json --scan-json artifacts/scan.json --benchmark-json artifacts/benchmark.json --claim-policy-json artifacts/claim-policy.json --security-json artifacts/security-check.json --source-eval-json artifacts/source-attribution-eval.json --audio-json artifacts/audio-benchmark.json --video-json artifacts/video-report.json --quality-json artifacts/quality-gate.json --metric-delta-json artifacts/metric-delta.json --out artifacts/readiness.json --md-out artifacts/readiness.md
```

Current public validation supports local pilot review wording only. For a bounded no-download release-gate smoke, use the "Bounded Release Gate Bundle" in `docs/deepfake-lens-benchmark-reproduction-guide.md`; it covers image, video, audio, provenance, failure-loop, claim-policy, release, security, and readiness commands and should remain `sample_only` on the bundled fixture.

Operational wording after the current implementation:

- Say "local evidence-bound pilot" or "lane-specific triage signal"; do not imply product-wide detection reliability.
- The bundled fixture and tiny manual holdout artifacts are sample/local evidence. Use stronger lane-specific wording only for documented held-out lane artifacts that pass count, split, threshold, calibration, and hash gates.
- Treat source labels as `source_hint` unless known-source and W7 held-out/open-set evidence pass.
- Treat provenance as neutral when missing and fail closed when official verifier evidence is not configured.
- Treat public benchmark farm runs as replay/accounting/failure/cap/trend evidence, not detector uplift.

## Operator Checks

- Treat the first-screen workbench as the case ledger: confirm the case identifier, evidence source authorization, local-first boundary, candidate-unvalidated rows, hash/check pending status, custody/audit notes pending status, verification required state, export draft state, and report-not-court-ready warning before sharing any artifact.
- Detector output requires expert review. Candidate signals, model scores, pixel scores, source hints, and generated report drafts are analysis outputs, not final truth.
- Confirm `security-check.json` passed before serving the web UI.
- This pilot supports loopback only. LAN or remote serving has no override and requires a separate product and security design.
- Treat multiprocessing as cancellation and crash lifecycle isolation only, not as a security sandbox. Workers retain the operator account's filesystem, environment, and network privileges.
- Keep original media local. Do not upload case material to external services through this tool.
- Record timeout and unsupported rows as limitations, not as clean negatives.
- Use `status=sample_ready` only for sample/local evidence lanes. Use `status=ready` only when full benchmark and source-attribution gates pass.
- Confirm generated reports avoid final-forensic, exact-generator, and authenticity-from-missing-metadata wording.

## Completeness Evidence Bundle

Run the local bundle when reviewing the current pilot workbench and QA surface:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" python scripts/deepfake_completeness_bundle.py --folder fixtures/deepfake-lens-sample --out artifacts/quality-gate/completeness-uplift-20260627 --evidence-root .omo/evidence/deepfake-lens-completeness-uplift-20260627 --headed-browser
```

The command writes `quality-gate.json`, `web-smoke.json`,
`worktree-audit.json`, `claim-scan.txt`, browser snapshot/screenshot/console
and layout evidence for 375/768/1280 widths, plus `cleanup-receipt.txt`.
Treat `claim-scan.txt` as a triage artifact: guardrail and policy references are
allowed, but positive overclaims still block the review.

The bundle proves the local workflow is rerunnable on the bundled fixture. It
does not prove broad detector reliability, legal admissibility, or exact media
truth. Detector output requires expert review, source media remains local, and a
report is `report not court-ready until reviewed`.

## Network boundary

- Scanning, reporting, claim-policy, release, and readiness commands run locally and must not upload user media.
- Network access is allowed only for explicit dataset/model acquisition commands chosen by the operator.
- Public dataset manifests marked `manual-gated` or `evaluation-only` must not be auto-downloaded, redistributed, trained on, or used for calibration unless the manifest license and split role allow it.
