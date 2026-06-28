# Deepfake Lens Benchmark Reproduction Guide

Benchmark artifacts are release evidence. They should be reproducible from local manifests, calibration reports, holdout reports, and model cards.

## Sample Benchmark Lane

```bash
python -m deepfake_lens dataset fixtures/deepfake-lens-sample --manifest-out artifacts/manifest.json --schema-out artifacts/schema.json --audit-out artifacts/audit.json
python -m deepfake_lens calibrate fixtures/deepfake-lens-sample --manifest artifacts/manifest.json --pixel off --out artifacts/calibration.json --report-out artifacts/calibration-report.json
python -m deepfake_lens calibrate fixtures/deepfake-lens-sample --manifest artifacts/manifest.json --pixel off --split train --eval-split test --out artifacts/holdout-calibration.json --eval-out artifacts/holdout-eval.json --holdout-report-out artifacts/holdout-report.json
python -m deepfake_lens fusion fixtures/deepfake-lens-sample --manifest artifacts/manifest.json --pixel off --optimize-weights --out artifacts/fusion-profile.json
python -m deepfake_lens benchmark fixtures/deepfake-lens-sample --manifest artifacts/manifest.json --pixel-modes off --fusion-profile artifacts/fusion-profile.json --calibration artifacts/calibration.json --json-out artifacts/benchmark.json --md-out artifacts/benchmark.md --html-out artifacts/benchmark.html
```

For claim evidence, validate the manifest during the benchmark run and keep the manifest-bound fields in the JSON:

```bash
python -m deepfake_lens benchmark data/public-heldout --manifest artifacts/heldout/image-heldout.json --validate-manifest --split heldout --json-out artifacts/heldout/image-benchmark.json --md-out artifacts/heldout/image-benchmark.md --html-out artifacts/heldout/image-benchmark.html
```

The output should include `manifest_validation`, `claim_ceiling`, `dataset_citations`, `split_leakage_status`, `supported_generator_families`, FPR/FNR, AP/AUROC, and SHA-256 values for hard examples. Tiny fallback manifests may be useful for smoke checks, but they must stay `sample-only`.

For video fallback runs, keep both artifacts: `benchmark --validate-manifest` for per-frame held-out metrics and `video --video-report-out --temporal-out` for per-video aggregation. The video report must include `input_mode`, `sampling_coverage`, top-frame SHA-256 values, `claim_ceiling`, and limitations. Existing frame directories are acceptable smoke evidence only when the report says `sample-only` and does not imply full-video manipulation proof.

For audio fallback runs, keep both artifacts: `audio` for file-level codec, waveform, taxonomy, model fail-closed, `sample_counts`, and `claim_ceiling`; and `benchmark --validate-manifest` for held-out EER/AP/AUROC/threshold operating points. A two-file ASVspoof/MLAAD/WaveFake-style fixture may prove the pipeline is wired, but readiness must continue to report audio as `sample-only` until positive and negative held-out counts meet the claim threshold.

## Public Dataset Preparation

Public data manifests must record `install_mode`, `redistribution`, `commercial_use`, `license`, `citation`, checksum, split role, modality, source/generator labels, and local path.

- `manual-gated`: the operator must download the dataset outside the default scan path, verify the license, and record checksums before use.
- `evaluation-only`: keep this split out of training, calibration, threshold selection, prompt/model selection, and hard-example mining.
- `hidden-final`: final-report-only. Never use it to tune thresholds, model profiles, source attribution, or fusion weights.
- unsupported datasets/models stay listed with the reason, such as gated access, missing license, missing checksum, incompatible runtime, missing checkpoint, or commercial-use unknown.

## Current Evidence Interpretation

Use the current evidence as a lane-specific pilot, not a product-wide detector claim:

- The bundled fixture release-gate bundle proves command wiring and conservative artifact generation. It is `sample_only`/local triage evidence and must not be promoted to broader detector-strength wording.
- Task-9 threshold artifacts carry the W8 `threshold_profile` contract and downgrade weak, uncertain, stale, same-split, or too-small evidence. The tiny fixture manual claim level remains local triage evidence, not public benchmark proof.
- Task-15 public benchmark farm artifacts record replay, accounting, failure, resource-cap, and trend evidence. Validation attempts are not detector uplift and do not improve AUROC/AP/FPR/FNR claims by themselves.
- Source attribution remains `source_hint` unless the known-source and W7 held-out/open-set gates pass.
- External verifier/provenance support remains fail-closed, import/offline-fixture-only, or unsupported unless official verifier evidence is configured. Missing provenance remains neutral.

## Image/Video/Audio Packs

Run image/video/audio packs separately, then merge the evidence through claim-policy and readiness:

```bash
python -m deepfake_lens benchmark artifacts/public-image-pack --manifest artifacts/manifests/image-heldout.json --validate-manifest --split test --json-out artifacts/image-benchmark.json --md-out artifacts/image-benchmark.md
python -m deepfake_lens video artifacts/public-video-pack --manifest artifacts/manifests/video-heldout.json --video-report-out artifacts/video-report.json --temporal-out artifacts/video-temporal.json --max-frames-per-video 32
python -m deepfake_lens audio artifacts/public-audio-pack --manifest artifacts/manifests/audio-heldout.json --out artifacts/audio-benchmark.json --max-analysis-seconds 20
python -m deepfake_lens claim-policy --scan-json artifacts/scan.json --eval-json artifacts/holdout-eval.json --holdout-report artifacts/holdout-report.json --source-eval artifacts/source-attribution-eval.json --model-card artifacts/model-card.json --benchmark artifacts/image-benchmark.json --out artifacts/claim-policy.json --md-out artifacts/claim-policy.md --claim-strength-out artifacts/claim-strength.json --claim-artifact-dir artifacts/claim-strength
python -m deepfake_lens readiness --release-json artifacts/release-check.json --scan-json artifacts/scan.json --benchmark-json artifacts/image-benchmark.json --claim-policy-json artifacts/claim-policy.json --security-json artifacts/security-check.json --source-eval-json artifacts/source-attribution-eval.json --audio-json artifacts/audio-benchmark.json --video-json artifacts/video-report.json --quality-json artifacts/quality-gate.json --out artifacts/readiness.json --md-out artifacts/readiness.md
```

The readiness output must expose modality statuses, `missing_metric_delta_evidence`, stale benchmark state, hidden-test leakage, unsupported optional verifier handling, and why any lane remains sample-only.

## Bounded Release Gate Bundle

This bundle is intentionally small so operators can reproduce the release gate without large downloads. It proves command wiring and conservative readiness only. Current public validation supports local pilot review wording, not broader release wording.

For real public data, replace `fixtures/deepfake-lens-sample` with the reviewed public pack and add `--validate-manifest` only after `dataset-validate` passes with license, citation, media type, checksum, and split fields. The fixture path below stays sample-only by design.

```bash
GATE=artifacts/release-gate
mkdir -p "$GATE"

# bounded public image command
python -m deepfake_lens dataset fixtures/deepfake-lens-sample --manifest-out "$GATE/manifest.json" --schema-out "$GATE/schema.json" --audit-out "$GATE/audit.json"
python -m deepfake_lens scan fixtures/deepfake-lens-sample --recursive --json-out "$GATE/scan.json" --mixed-json-out "$GATE/mixed.json" --format json
python -m deepfake_lens calibrate fixtures/deepfake-lens-sample --manifest "$GATE/manifest.json" --pixel off --split train --eval-split test --out "$GATE/holdout-calibration.json" --eval-out "$GATE/holdout-eval.json" --holdout-report-out "$GATE/holdout-report.json"
python -m deepfake_lens benchmark fixtures/deepfake-lens-sample --manifest "$GATE/manifest.json" --split test --pixel-modes off --json-out "$GATE/image-benchmark.json" --md-out "$GATE/image-benchmark.md"

# bounded public video command
python -m deepfake_lens video fixtures/deepfake-lens-sample --out "$GATE/video-plan.json" --frame-root "$GATE/video-frames" --video-report-out "$GATE/video-report.json" --temporal-out "$GATE/video-temporal.json" --max-frames-per-video 4 --pixel off

# bounded public audio command
python -m deepfake_lens audio fixtures/deepfake-lens-sample --out "$GATE/audio-benchmark.json" --artifact-root "$GATE/audio-artifacts" --max-analysis-seconds 20

# bounded provenance command
python -m deepfake_lens content-provenance fixtures/deepfake-lens-sample --out "$GATE/content-provenance.json"

# bounded failure-loop command
python -m deepfake_lens failure-loop --eval "$GATE/holdout-eval.json" --scan "$GATE/scan.json" --out "$GATE/failure-loop.json" --md-out "$GATE/failure-loop.md" --max-cases 20

# bounded claim-policy command
python -m deepfake_lens claim-policy --scan-json "$GATE/scan.json" --eval-json "$GATE/holdout-eval.json" --holdout-report "$GATE/holdout-report.json" --benchmark "$GATE/image-benchmark.json" --out "$GATE/claim-policy.json" --md-out "$GATE/claim-policy.md" --claim-artifact-dir "$GATE/claim-strength"

python -m deepfake_lens release --out "$GATE/release-check.json" --pipx-check-out "$GATE/pipx-check.json" --bundle-dir "$GATE/release-bundle"
python -m deepfake_lens security --out "$GATE/security-check.json"
printf '{"status":"sample_only","reason":"bounded fixture quality gate"}\n' > "$GATE/quality-gate.json"
printf '{"status":"not_available","reason":"no detector-uplift metric delta in bounded fixture gate"}\n' > "$GATE/metric-delta.json"

# bounded readiness command
python -m deepfake_lens readiness --release-json "$GATE/release-check.json" --scan-json "$GATE/scan.json" --benchmark-json "$GATE/image-benchmark.json" --claim-policy-json "$GATE/claim-policy.json" --security-json "$GATE/security-check.json" --audio-json "$GATE/audio-benchmark.json" --video-json "$GATE/video-report.json" --quality-json "$GATE/quality-gate.json" --metric-delta-json "$GATE/metric-delta.json" --out "$GATE/readiness.json" --md-out "$GATE/readiness.md"
```

## Full Release Lane

Full release readiness also needs at least one claimable model benchmark row and ready source-attribution evidence. Keep heavy public benchmark runs in a manual or scheduled lane so lightweight PRs stay fast.

## Reproduction Notes

- Preserve `manifest_sha256` in calibration and holdout reports.
- Keep benchmark JSON and Markdown together.
- Use held-out or separate-manifest evaluation for source claims.
- If a lane lacks benchmark evidence, label it sample-only or unsupported.
- Treat `heldout`, `holdout`, and `held-out` as the same split filter spelling, then rely on `dataset-validate` for the actual leakage decision.
