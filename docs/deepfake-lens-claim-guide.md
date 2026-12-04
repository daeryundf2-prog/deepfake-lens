# Deepfake Lens Claim Guide

Deepfake Lens claim language is evidence-bound. The operator should quote the claim policy artifact, not improvise stronger wording.

## Allowed Claim Levels

- `L0`: no usable claim; evidence is missing or unsupported.
- `L1`: sample/local screening only.
- `L2`: calibrated local evidence exists but external benchmark evidence is incomplete.
- `L3`: benchmarked and hash-backed evidence exists for the specific lane.
- Higher internal levels are reserved for independently reviewed benchmark or provenance evidence. Product output still reports bounded evidence rather than final certainty.

## How Strong Can We Claim?

Use this mapping in user-facing reports:

- L0: say the evidence is inconclusive or unsupported.
- L1: say the tool found an experimental local signal.
- L2: say the file is an internal triage candidate.
- L3: say the configured benchmark and threshold support a calibrated suspicion for the documented lane.
- higher internal levels: say only that the specific benchmark, provenance, or verifier evidence exists for that lane; do not use legal certainty language.

Current public validation supports only local pilot review wording.

The current operator-facing release claim is narrower than the highest level vocabulary:

- Overall product: local, evidence-bound pilot for authorized triage only.
- Image lane: stronger lane wording only for documented hash-backed held-out image evidence that passes the threshold/readiness contract. The bundled tiny fixture and task-9 manual holdout artifact remain local triage evidence.
- Video lane: `L1` or sample-only until held-out positive and negative video counts plus per-video metrics meet the lane gate.
- Audio lane: sample-only until direct spoof/bonafide held-out counts and operating metrics meet the lane gate.
- Source lane: `source_hint` unless the known-source and W7 held-out/open-set gates pass. Pixel output, metadata text, or stale source-eval artifacts must not become exact generator attribution.
- Provenance lane: unsupported, imported, or offline-fixture-only unless non-conflicting official positive and negative verifier evidence is configured. Missing provenance, watermark, or metadata is neutral.
- Public benchmark farm output: replay/accounting/failure/cap/trend evidence only. Validation attempts are not detector performance uplift.

The local workbench follows the same claim boundary in its decision cockpit.
It asks whether media is a deepfake candidate, then separates the evidence
source, media/video candidates, candidate or suspicion signals, analysis status,
verification status, export draft, and report review state. The cockpit wording
must preserve candidate-signal and expert-review language; it must not turn
detector output into a final media identity or authenticity conclusion.

Use these exact claim boundaries when writing reports or release notes:

- sample-only can claim: the local pipeline executed on bounded samples
- sample-only cannot claim: broad detector reliability or production accuracy
- L2 can claim: calibrated local triage for the documented artifact set
- L2 cannot claim: public-dataset generalization
- benchmark-backed evidence can claim: lane-specific suspicion with hash-backed artifacts
- benchmark-backed evidence cannot claim: product-wide detection, legal certainty, or exact generator attribution without separate provenance/source gates

## Readiness Governance

Readiness reports include `claim_strength_governance`. Treat it as the highest-priority wording contract:

- Failed required public dataset rows for AIGC, Defactify, ForgeSpectrum, or X-AIGD keep readiness at `sample_only` or lower even when aggregate scores look high.
- Weak, uncertain, poorly calibrated, stale, same-split, or too-small threshold evidence downgrades to `L2` or sample-only.
- One passing modality lane permits only narrow lane wording, for example `image_lane_only`.
- Broad release wording requires multiple passing modality lanes and no failed required public dataset gate.
- `score_target_supported=true` is allowed only when the broad release contract is also allowed.

## Forbidden Wording

Do not say:

- "legal certainty"
- "confirmed generator"
- "100 percent accurate"
- "works for all deepfakes"
- "cloud verified" unless a separate official cloud integration artifact exists
- "authentic" or "human-made" because metadata, C2PA, SynthID, or watermark evidence is missing

## Release Requirement

Run claim policy before release packaging:

```bash
python -m deepfake_lens claim-policy --scan-json artifacts/scan.json --eval-json artifacts/holdout-eval.json --holdout-report artifacts/holdout-report.json --source-eval artifacts/source-attribution-eval.json --model-card artifacts/model-card.json --benchmark artifacts/benchmark.json --out artifacts/claim-policy.json --md-out artifacts/claim-policy.md --claim-artifact-dir artifacts/claim-strength/release
```
