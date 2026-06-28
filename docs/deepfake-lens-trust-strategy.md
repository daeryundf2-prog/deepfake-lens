# Deepfake Lens Trust Strategy

This plan turns Deepfake Lens from a local smoke detector into a detector that can support careful local use.

## Current Truth

- Local pixel scores can rank some AI images above real images, but the default threshold is too conservative for recent public data.
- A threshold must be calibrated on labeled local data before any practical folder scan is trusted.
- Same-run auto calibration is useful for tuning, but held-out calibration/test splits are required before claim language improves.
- `train-detector` now provides a dependency-light local pixel detector MVP that can be routed through `--model-path`; it is still a baseline until validated on public holdout data.
- The stronger-model registry now includes fast local Nonescape ONNX, DDA generalization, LIDA source-attribution, D3QE autoregressive-specialist, IVY-xDETECTOR explainability, HEDGE/LPT robust-ensemble references, and AIGI-Det-Calib calibration references. They are scaffolds until checkpoint, license, checksum, and held-out benchmark evidence are recorded.
- C2PA and official watermark/provenance signals are stronger evidence than pixel-only inference when present.
- Absence of provenance or watermark evidence is not proof that a file is real.
- Exact generator/source naming is now tracked as its own evidence method registry through `ai-sources --methods`: verified provenance, official watermark, embedded workflow metadata, platform context, closed-set source models, retrieval galleries, video fusion, opt-in origin tracing, and claim-policy fusion each have separate claim boundaries.

## Operating Modes

| mode | command pattern | use |
| --- | --- | --- |
| Smoke check | `eval --pixel deep` | Measures raw score quality without changing the default threshold. |
| Auto-calibrated eval | `eval --pixel deep --auto-threshold --target-fpr 0.05 --calibration-out calibration.json` | Applies a target-FPR threshold to labeled data and writes a reusable profile. |
| Split holdout calibration | `calibrate --split val --eval-split test --holdout-report-out holdout.json` | Fits threshold on calibration data and applies it to a non-overlapping test split. |
| Local pixel detector MVP | `train-detector --split train --eval-split test --out local-pixel-detector.json` | Trains an AI/real pixel-centroid profile and evaluates it through the normal model adapter path. |
| Strong open detector pack | `models --profile-pack-dir artifacts/model-profiles --checkpoint-dir models --allow-external-command` | Writes Nonescape/DDA/LIDA/D3QE/FSD/AIDE/SPAI profile scaffolds and stack profiles, all fail-closed until validated. |
| Holdout benchmark | `benchmark --auto-threshold --target-fpr 0.05` | Compares pixel modes/model profiles with threshold source recorded per row. |
| Release candidate | `scan --pixel deep --model-path detector-stack.json` plus a calibration/profile workflow | Only after pixel coverage, external model coverage, and held-out metrics are claimable. |

## Quality Gates

1. Pixel coverage must be at least 95% for image datasets.
2. Calibration data must include both real and AI samples, with at least 20 samples per side for minimum claimability.
3. A production threshold must target a declared false-positive rate, normally 1% or 5%.
4. Public-data reports must list generator misses; any generator with 0% detection remains an explicit unsupported area.
5. External model profiles must fail closed when checkpoints or official commands are unavailable.
6. C2PA/SynthID/provenance results must be reported separately from pixel inference.
7. Evaluation must not use dataset folder names or filenames as source hints; labeled dataset paths such as `1_fake/Flux` are ground truth, not detector evidence.
8. `pixel off` plus no external model is smoke-only evidence, even if score ranking looks good from metadata or image dimensions.
9. `train-detector` output must be evaluated on a non-overlapping split or holdout manifest before it is used in release claims.
10. Exact generator claims require either verified provenance/provider verifier evidence or a ready source-attribution model with held-out source-eval, open-set rejection, and robustness artifacts.
11. Opt-in online origin tracing must never run in the default local mode; any external lookup artifact must record user authorization, URL, timestamp, and hash/visual-match evidence.
12. Static hygiene must follow `docs/deepfake-lens-quality-spec.md`: all first-party detector modules remain importable, confirmed unused imports are removed, optional dependency probes stay fail-closed, and any skipped lint/e2e scope is recorded as a known gap.
13. Local web changes must pass `scripts/web_smoke.py`; CLI-only success is not enough for web UI claims.
14. Audio/video detector profiles remain scaffold-level until checkpoint availability, media-specific held-out metrics, and source-attribution/open-set evidence are attached.
15. Hard-example manifests are regression/review packs only. They must remain separate from train, calibration, and held-out claim manifests, and any matching SHA-256 hash in those protected splits blocks the release note until leakage is resolved.
16. Case reports must keep a stable schema with per-file SHA-256, evidence classes, claim level, threshold basis, limitations, and reproduce command. Shareable evidence package manifests must hash derived artifacts and exclude source media unless explicitly included.
17. The completeness bundle command `python scripts/deepfake_completeness_bundle.py --folder fixtures/deepfake-lens-sample --out artifacts/quality-gate/completeness-uplift-20260627 --evidence-root .omo/evidence/deepfake-lens-completeness-uplift-20260627 --headed-browser` is QA evidence for local workflow reviewability. It records `quality-gate.json`, `web-smoke.json`, `worktree-audit.json`, `claim-scan.txt`, browser evidence, and `cleanup-receipt.txt`, but detector strength did not increase.

## Immediate Development Roadmap

1. Use `train-detector --split train` to create a local pixel detector profile, then route it through `eval --model-path`.
2. Use `calibrate --split val --eval-split test` as the default threshold loop for claimable reports.
3. Store calibration, holdout eval, and holdout report profiles beside every public-data run and require `threshold_source` in benchmark rows.
4. Expand public datasets by generator family, especially generators that are currently missed.
5. Add official C2PA verification as a local provenance adapter before claiming exact source.
6. Connect Nonescape mini ONNX first because it is the fastest local open profile, then benchmark DDA and SPAI for robustness and LIDA/FSD for source-attribution evidence.
7. Add AIGI-Det-Calib-style logit calibration after raw external profile scores are available; do not calibrate missing or fail-closed profiles.
8. Train neural baselines only with split/holdout manifests, never same-data proof.
9. Generate `ai-source-methods.json` for every serious run so reviewers can see which path was used to name a generator and why unsupported paths stayed as hints.

## Claim Policy

- Allowed after auto calibration: "This run separates some AI images from real images at the selected target false-positive rate."
- Not allowed after same-run auto calibration: "This detector is generally reliable."
- Allowed after held-out multi-dataset benchmark: "This detector is validated on these datasets and generator families."
- Never allowed from pixel-only evidence: exact generator proof for arbitrary stripped images.
