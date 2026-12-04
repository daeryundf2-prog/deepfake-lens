# Deepfake Lens CLI

`deepfake-lens` is the first local scanning engine for the AI-generated material checker.

It is intentionally CLI-first:

- Faster to validate than a browser UI.
- Better for large folders.
- Reusable later from a local web app or localhost API.
- No upload, login, cloud AI API, or new runtime dependency.

## Usage

```sh
python -m deepfake_lens scan /path/to/folder
python -m deepfake_lens scan /path/to/folder --include-low
python -m deepfake_lens scan /path/to/folder --recursive --max-files 5000
python -m deepfake_lens scan /path/to/folder --json-out report.json --csv-out report.csv
python -m deepfake_lens scan /path/to/folder --pixel fast
python -m deepfake_lens scan /path/to/folder --pixel deep --heatmaps --heatmap-dir heatmaps
python -m deepfake_lens scan /path/to/folder --pixel deep --cache .cache/deepfake-lens.json --workers 4 --html-out report.html --pdf-out report.pdf
python -m deepfake_lens scan /path/to/folder --calibration calibration.json --json-out report.json --format json
python -m deepfake_lens scan /path/to/folder --recursive --resume --checkpoint-every 25 --mixed-json-out mixed-report.json
python -m deepfake_lens scan /path/to/folder --recursive --resume --progress-jsonl progress.jsonl --job-manifest-out scan-job.json --json-out report.json
python -m deepfake_lens scan /path/to/folder --recursive --dedupe --hash-db .cache/hashes.json --max-file-bytes 25000000
python -m deepfake_lens scan /path/to/folder --recursive --workers 4 --per-file-timeout-seconds 30 --audio-max-analysis-seconds 120 --max-file-bytes 25000000
python -m deepfake_lens scan /path/to/folder --path-list manifest.paths --cache scan-cache.json --json-out scan.json --format json
python -m deepfake_lens scan-plan /path/to/folder --recursive --chunk-size 1000 --chunk-dir scan-chunks --out large-scan-plan.json --workers 4 --per-file-timeout-seconds 30 --audio-max-analysis-seconds 120 --max-file-bytes 25000000
python -m deepfake_lens scan /path/to/folder --path-list scan-chunks/chunk-0001.paths --cache scan-chunks/cache/chunk-0001.cache.json --progress-jsonl scan-chunks/progress/chunk-0001.progress.jsonl --json-out scan-chunks/results/chunk-0001.scan.json --format json
python -m deepfake_lens scan-status --progress-jsonl scan-chunks/progress/chunk-0001.progress.jsonl --cache scan-chunks/cache/chunk-0001.cache.json --scan-json scan-chunks/results/chunk-0001.scan.json --out chunk-status.json
python -m deepfake_lens scan-merge scan-chunks/results/*.scan.json --out merged-scan.json
python -m deepfake_lens collect /path/to/dataset-root --out collection-plan.json
python -m deepfake_lens datasets --modality image --json-out dataset-sources.json --md-out dataset-sources.md --verify --verify-out dataset-source-verification.json --acquisition-plan-out dataset-acquisition-plan.json --acquisition-md-out dataset-acquisition-plan.md --benchmark-scaffold-out benchmark-scaffold.json --support-matrix-md-out support-matrix.md --ntire-matrix-out ntire-matrix.json --ntire-matrix-md-out ntire-matrix.md
python -m deepfake_lens ai-sources --json-out ai-source-profiles.json --md-out ai-source-profiles.md
python -m deepfake_lens ai-sources --methods --json-out ai-source-methods.json --md-out ai-source-methods.md
python -m deepfake_lens content-provenance /path/to/folder --out content-provenance.json
python -m deepfake_lens red-team /path/to/folder --out redteam.json --md-out redteam.md
python -m deepfake_lens dataset /path/to/dataset --manifest-out dataset-manifest.json --schema-out ground-truth-schema.json --fingerprints --checksum-out checksums.sha256 --audit-out audit.json --provenance-json-out provenance.json --provenance-html-out provenance.html --split-out split.json --robustness-out robustness.json
python -m deepfake_lens dataset-fetch --source aigc --rows 100 --out-root data/raw/aigc-smoke --summary-out artifacts/aigc-fetch.json
python -m deepfake_lens dataset-fetch --source defactify --split train --rows 300 --out-root data/raw/defactify-smoke --summary-out artifacts/defactify-fetch.json
python -m deepfake_lens dataset-fetch --source forgespectrum --split validation --rows 120 --out-root data/raw/forgespectrum-smoke --summary-out artifacts/forgespectrum-fetch.json
python -m deepfake_lens dataset-fetch --source project1 --split val --rows 100 --out-root data/raw/project1-smoke --summary-out artifacts/project1-fetch.json
python -m deepfake_lens dataset-fetch --source x-aigd --split labeled_test --rows 25 --out-root data/raw/x-aigd-smoke --summary-out artifacts/x-aigd-fetch.json
python -m deepfake_lens dataset-fetch --source avgen-video --categories animals --per-model 1 --out-root data/raw/avgen-video-smoke --summary-out artifacts/avgen-fetch.json
python -m deepfake_lens dataset-import labels.csv --root /path/to/dataset --preset auto --out imported-manifest.json
python -m deepfake_lens eval /path/to/dataset --manifest dataset-manifest.json --pixel deep --localization --heatmap-dir heatmaps --json-out eval.json --html-out benchmark.html --case-html-out cases.html --case-review-jsonl-out review.jsonl --overlay-html-out overlay.html --localization-benchmark-out localization.json --patch-manifest-out patches.json --patch-html-out patches.html --false-positive-out fp.jsonl --false-negative-out fn.jsonl
python -m deepfake_lens eval /path/to/dataset --manifest dataset-manifest.json --pixel deep --auto-threshold --target-fpr 0.05 --calibration-out calibration.json --json-out eval-auto.json
python -m deepfake_lens calibrate /path/to/dataset --manifest dataset-manifest.json --pixel deep --split val --eval-split test --target-fpr 0.05 --out calibration.json --eval-out holdout-eval.json --holdout-report-out holdout-report.json
python -m deepfake_lens hard-examples --eval eval.json --source-eval source-eval.json --current-eval current-eval.json --train-manifest train.json --out hard-examples.json --manifest-out hard-manifest.json --md-out hard-examples.md --label-source public-benchmark --license CC-BY-4.0 --source-permission redistribution_allowed --media-type image --detector-profile heldout-v1
python -m deepfake_lens public-smoke-report --eval eval.json --out public-smoke.json --md-out public-smoke.md
python -m deepfake_lens claim-policy --scan-json scan.json --eval-json eval.json --holdout-report holdout-report.json --source-eval source-eval.json --model-card model-card.json --benchmark benchmark.json --out claim-policy.json --md-out claim-policy.md --claim-artifact-dir artifacts/claim-strength/run
python -m deepfake_lens repro-package --command "python -m deepfake_lens scan /path/to/folder --json-out scan.json" --input dataset-manifest.json --artifact scan.json --out repro.json --md-out repro.md
python -m deepfake_lens localization-patches eval.json --out patches.json --html-out patches.html
python -m deepfake_lens eval /path/to/dataset --manifest dataset-manifest.json --pixel deep --robustness --json-out robustness-eval.json
python -m deepfake_lens review review.jsonl --root /path/to/dataset --out review-feedback.json --manifest-out reviewed-manifest.json --csv-out review-feedback.csv --html-out review-feedback.html
python -m deepfake_lens benchmark /path/to/dataset --manifest reviewed-manifest.json --pixel-modes off,deep --model-path aide-profile.json --calibration calibration.json --auto-threshold --target-fpr 0.05 --localization --json-out matrix.json --md-out matrix.md --html-out matrix.html
python -m deepfake_lens benchmark-suite data/raw data/holdout --pixel-modes off,deep --out suite.json
python -m deepfake_lens fusion /path/to/dataset --manifest reviewed-manifest.json --pixel deep --model-path aide-profile.json --target-fpr 0.05 --optimize-weights --out fusion-profile.json
python -m deepfake_lens scan /path/to/folder --fusion-profile fusion-profile.json
python -m deepfake_lens benchmark /path/to/dataset --manifest reviewed-manifest.json --pixel-modes off,fast,deep --fusion-profile fusion-profile.json --calibration calibration.json --json-out matrix.json
python -m deepfake_lens calibrate /path/to/dataset --manifest reviewed-manifest.json --pixel deep --model-path aide-profile.json --out calibration.json --report-out calibration-report.json
python -m deepfake_lens train /path/to/dataset --manifest reviewed-manifest.json --pixel deep --out portable-model.json
python -m deepfake_lens train-detector /path/to/dataset --manifest reviewed-manifest.json --split train --out local-pixel-detector.json --eval-split test --eval-out local-pixel-detector-eval.json
python -m deepfake_lens source-train /path/to/dataset --manifest reviewed-manifest.json --out source-model.json
python -m deepfake_lens source-eval /path/to/dataset --manifest reviewed-manifest.json --model source-model.json --out source-eval.json
python -m deepfake_lens source-robustness /path/to/dataset --model source-model.json --plan-out source-robustness-plan.json --out source-robustness-eval.json
python -m deepfake_lens model-card --model source-model.json --source-eval source-eval.json --manifest reviewed-manifest.json --out model-card.json --md-out model-card.md
python -m deepfake_lens scan /path/to/folder --model-path source-model.json
python -m deepfake_lens train-neural-plan /path/to/dataset --manifest reviewed-manifest.json --out neural-plan.json --output-dir neural-run-001
python -m deepfake_lens models --json-out detector-registry.json
python -m deepfake_lens models --candidate aide-iclr-2025 --checkpoint models/aide.onnx --profile-out aide-profile.json --adapter-plan-out aide-adapter-plan.json
python -m deepfake_lens models --candidate nonescape-2026 --checkpoint models/nonescape-mini-v0.onnx --profile-out nonescape-profile.json --adapter-plan-out nonescape-adapter-plan.json
python -m deepfake_lens models --candidate nonescape-2026 --checkpoint models/nonescape-mini-v0.safetensors --runtime external-command --allow-external-command --profile-out nonescape-safetensors-profile.json
python -m deepfake_lens models --candidate aide-iclr-2025 --runtime external-command --checkpoint models/aide.pth --allow-external-command --profile-out aide-command-profile.json
python -m deepfake_lens models --candidate dda-neurips-2025 --runtime external-command --checkpoint models/dda.pth --allow-external-command --profile-out dda-command-profile.json
python -m deepfake_lens models --candidate lida-cvpr-2026 --runtime external-command --checkpoint models/lida.pth --allow-external-command --profile-out lida-command-profile.json
python -m deepfake_lens models --candidate fsd-cvpr-2025 --runtime fsd --profile-out fsd-profile.json --check-profile fsd-profile.json --check-image samples --check-out fsd-check.json
python -m deepfake_lens models --stack-model aide-command-profile.json:2 --stack-model fsd-profile.json:1 --stack-out detector-stack.json
python -m deepfake_lens models --adapter-matrix-out adapter-matrix.json --validation-suite-out adapter-validation-suite.json --validation-root data/raw
python -m deepfake_lens models --zero-shot-plan-out zero-shot-plan.json --validation-root data/raw --checkpoint-dir models
python -m deepfake_lens models --profile-pack-dir artifacts/model-profiles --checkpoint-dir models
python -m deepfake_lens models --media audio --audio-profile-pack-dir artifacts/audio-model-profiles --checkpoint-dir models
python -m deepfake_lens models --candidate wavlm-deepfake-audio-forensics-hf --audio-profile-out artifacts/wavlm-audio-profile.json --adapter-plan-out artifacts/wavlm-audio-adapter-plan.json
python -m deepfake_lens tiles samples/image.png --max-side 512 --heatmap-out tiles.heatmap.png --out tiles.json
python -m deepfake_lens video /path/to/videos --out video-plan.json --frame-root extracted-frames --max-frames-per-video 240
python -m deepfake_lens video /path/to/videos --out video-plan.json --frame-root extracted-frames --extract --manifest-out video-frame-manifest.json --eval-out video-frame-eval.json --video-report-out video-report.json --temporal-out temporal-consistency.json --pixel deep --max-frames-per-video 240 --extract-timeout-seconds 120
python -m deepfake_lens temporal frame-scan.json --out temporal-consistency.json
python -m deepfake_lens audio /path/to/audio --out audio-analysis.json --max-analysis-seconds 120
python -m deepfake_lens perf /path/to/folder --pixel-modes off,fast,deep --worker-counts 1,4 --runs 3 --cache .cache/scan.json --hash-db .cache/hashes.json --max-file-bytes 25000000 --per-file-timeout-seconds 30 --out perf.json --md-out perf.md
python -m deepfake_lens security --out security-check.json
python -m deepfake_lens release --out release-check.json --pipx-check-out pipx-check.json --bundle-dir release-bundle
python -m deepfake_lens web --folder /path/to/folder
```

The pilot web command is local-only: `--host 127.0.0.1` and `--host localhost` are accepted, while IPv6 loopback (`::1`) and non-loopback hosts fail with `local_only_required`. The current server uses an IPv4 listener and has no LAN exposure mode.

## Operator Contracts

Stable CLI exit codes:

| Code | Meaning |
| --- | --- |
| 0 | success |
| 1 | internal error |
| 2 | unsupported input, including a missing or non-directory scan target |
| 3 | missing optional dependency needed for the requested operation |
| 4 | invalid manifest, including malformed JSONL path-list rows |

Resumable scans use a SHA-256 keyed cache. A second scan with the same file content and compatible scan options records cached rows with `resume_status="skipped_cached_hash"` and increments `summary.cached`.

The local web server exposes `/api/schema` so operator automation can discover `/api/scan`, `/api/compare`, `/api/plan`, `/api/status`, `/api/result`, `/api/job/start`, and `/api/job/status` without scraping the UI. The schema repeats the CLI exit-code contract, publishes the current local compute limits, and returns the per-session CSRF token only after exact loopback `Host` and browser-origin checks. Mutating operations use POST JSON with `X-Deepfake-Lens-Token`; GET routes are limited to index/schema/status/result/job-status/heatmap style reads, and unsafe absolute paths outside the selected folder or repository workspace return structured JSON errors.

The pilot web process admits at most two aggregate scan/compare operations at once. Request boundaries cap scan/plan inputs at 5,000 files, compare inputs at 500 files and four model profiles, workers at eight, a single file at 2 GiB, per-file analysis at 3,600 seconds, audio analysis at 600 seconds, and plan chunk/checkpoint sizes at 5,000. Values outside these limits fail with `invalid_resource_parameter`; work submitted while both compute slots are occupied fails with `compute_capacity_exceeded` instead of entering an unbounded queue.

Structured local web errors use `error` and `message`, with optional `method`,
`required_method`, `detail`, `field`, `reason`, `path`, and `allowed_roots`
fields when the source can name them. Current local error codes include
`method_not_allowed`, `csrf_required`, `invalid_json_body`, `json_body_must_be_object`,
`path_not_allowed`, `missing_result_path`, `invalid_result_artifact`,
`missing_report_path`, `invalid_report_artifact`, `scan_status_failed`,
`report_merge_failed`, `temporal_analysis_failed`, `path_not_allowed` with
`reason="entry_outside_scan_root"`, and `invalid_path_list` with
`reason="malformed_entry"`, `invalid_resource_parameter`, and
`compute_capacity_exceeded`. These errors describe local request/artifact
handling only; they do not change claim strength.

The web workbench decision cockpit keeps the operator flow explicit:
`Evidence source`, `Media / video candidates`, `Candidate / suspicion signals`,
`Analysis status`, `Verification status`, `Export draft`, and
`Report review state`. The visible state tokens stay conservative:
`local-first`, `candidate-unvalidated`, `analysis pending`,
`detector output requires review`, `verification required`, `export draft`, and
`report not court-ready until reviewed`.

Package boundary ownership is staged into new modules while legacy imports stay
as compatibility shims. Current owner modules are
`deepfake_lens.scan.web_payloads`, `deepfake_lens.web.security`,
`deepfake_lens.web.errors`, `deepfake_lens.reporting.web_payloads`, and
`deepfake_lens.claim_policy.status_contract`; legacy import paths
`deepfake_lens.webapp_scan_payloads`, `deepfake_lens.web_security`,
`deepfake_lens.webapp_errors`, `deepfake_lens.webapp_reports`, and
`deepfake_lens.claim_status_contract` re-export the same public symbols for
callers that have not moved yet.

If installed from the package, the entry point is:

```sh
deepfake-lens scan /path/to/folder
```

## Calibration Contracts

`calibrate` writes a deterministic `calibration_contract` with the manifest SHA-256, split ID, media type, profile ID, target false-positive rate, chosen threshold, metric-table hash, and confidence interval when enough held-out data is present. Re-running calibration against the same manifest and score profile should produce the same contract hash.

`scan --calibration` embeds calibration metadata in scan JSON, `benchmark --calibration` attaches the loaded contract/status to each benchmark row, and `release` blocks model-release readiness when required calibration or holdout reports are missing or stale. A stale contract means the manifest checksum no longer matches the manifest used to choose the threshold; stale calibration also blocks L3+ claim wording.

## Dataset Claim Gate

`dataset-validate` is the gate before using a manifest for benchmark claim wording. A claimable manifest records `media_type`, `label`, `split`, `sha256`, `source_dataset`, `license`, `citation_url`, and positive-row `source_label`; it also rejects duplicate SHA-256 or perceptual hashes crossing train/calibration/held-out/regression splits. Small fallback manifests can pass validation while still returning `claim_ceiling="sample-only"`.

`benchmark --validate-manifest --manifest <manifest> --split heldout` resolves `heldout`, `holdout`, and `held-out` to the held-out split family before scoring. The benchmark JSON embeds `manifest_validation`, top-level and row-level `claim_ceiling`, `dataset_citations`, `source_datasets`, `split_leakage_status`, `sample_counts`, and `supported_generator_families`. Rows from `sample-only`, `not-claimable`, or `unsupported` manifests are downgraded to smoke evidence even when the command exits 0. Hard examples include per-file SHA-256 values resolved relative to the validated dataset root so false positives and false negatives can be reviewed without trusting filenames alone.

## Local-First Privacy Boundary

Deepfake Lens is local-first. `scan`, `report`, `eval`, `benchmark`, `benchmark-suite`, `calibrate`, `train`, `source-train`, `source-eval`, `video`, `temporal`, `perf`, and the default web review (`web`) read local source media and write local artifacts only. The local-first scan/report/benchmark/web review do not upload media contract means there is no hidden upload, telemetry, or cloud AI call in these local review paths. The pilot web command binds to loopback only and has no LAN exposure mode.

Network-capable behavior is limited to opt-in source checks, and network is limited to explicitly named fetch/install/update commands: `dataset-fetch` downloads bounded public dataset samples, `datasets --verify` can check source URLs, package install/update commands such as `pipx install .`, `python -m pip install --upgrade pipx`, and `git submodule update --init --recursive` contact their configured remotes, and trusted external-command or verifier profiles only run when explicitly configured by the operator. The shareable packages exclude original media by default rule means `repro-package` records commands, environment metadata, checksums, and artifact hashes, not source media contents.

## Supported Files

- `.png`
- `.jpg`
- `.jpeg`
- `.webp`
- `.mp4` / `.mov` / `.webm` / `.mkv` through the `video` and `report` commands
- `.wav` / `.flac` / `.mp3` / `.m4a` / `.aac` / `.ogg` / `.opus` through the `audio`, `eval`, and `benchmark` commands
- `.txt`
- `.md`

## Detection Strategy

For large-folder speed, the CLI is metadata-first:

- Reads only a bounded prefix of image files by default.
- Extracts PNG `tEXt`, `iTXt`, and `zTXt` chunks.
- Searches image headers for explicit generation metadata.
- Reads only a bounded prefix of text files.
- Sorts high/medium/unknown candidates before low-signal and unsupported files.

Pixel-level analysis is opt-in:

- `--pixel off` keeps the default metadata-first scanner.
- `--pixel fast` adds local pixel, spectral/statistical, reconstruction, retrieval, compositing, fuzzy-fusion, and external-baseline adapter experts.
- `--pixel deep` also adds SAFE-style local manipulation/localization.
- `--heatmaps` with `--pixel deep` writes small PNG heatmaps for localization review.
- PNG pixels are decoded with the built-in reader. JPEG/WebP and other non-PNG image formats use Pillow when installed, then fall back to local `ffmpeg` decoding when Pillow is unavailable so public JPG/WebP datasets are not silently under-scored.
- `eval` reports `pixel_coverage`, `runtime_environment`, and `runtime_warnings` when pixel evidence was requested but unavailable in a broken environment.
- Ivy-xDetector can be used as an external baseline by placing a sidecar next to the image, for example `image.png.ivy.json` or `image.ivy.json`, with `score`, `fake_score`, `probability`, or `label`.
- `--model-path` can point to a JSON score profile, a sidecar profile, direct ONNX/TorchScript weights, trusted external-command profiles, optional FSD source-attribution profiles, Hugging Face image/audio-classification profiles with local cached weights, researched audio detector/watermark profiles, or a weighted model-stack profile. ONNX Runtime, PyTorch, transformers, NumPy, and FSD-style packages remain optional local runtime dependencies rather than mandatory install requirements.
- Image OCR text can be included by placing `image.png.ocr.txt` or `image.ocr.txt` beside the image; the OCR text is scored with the same local text detector.

The recent-research layer is represented in the JSON report as named experts:

1. `difference_in_difference_reconstruction`
2. `spark_il_spectral_retrieval`
3. `low_correlation_fractal_signal`
4. `alpha_blending_compositing`
5. `safe_pixel_localization`
6. `vrag_dfd_local_retrieval`
7. `reveal_evidence_chain`
8. `agentfox_explainable_summary`
9. `fuzzy_decision_tree_fusion`
10. `ivy_xdetector_adapter`

## Source Guessing

High-confidence source guesses require explicit metadata or known workflow fields:

- Stable Diffusion / A1111
- ComfyUI
- Midjourney / Niji
- OpenAI GPT Image / DALL-E / Sora
- Google Imagen / Gemini / Veo
- Adobe Firefly
- Runway Gen
- Kling AI
- ByteDance Seedance
- Alibaba Wan
- LTX Video
- Tencent HunyuanVideo
- Luma Dream Machine / Ray
- Pika
- Flux / Black Forest Labs
- Leonardo.ai
- NovelAI
- Ideogram
- Recraft
- Canva AI / Magic Media
- Grok / xAI

Text source guesses are only made when the text directly names a tool or contains assistant self-reference.
`ai-sources` lists the source registry, including current response checks for image, video, and text tools. `ai-sources --methods` lists the evidence paths used to find the likely generator: verified C2PA/Content Credentials, official watermark/SynthID verifier outputs, embedded workflow metadata, platform job/project context, closed-set pixel source models, retrieval fingerprint galleries, video temporal/frame fusion, opt-in origin tracing, and claim-policy evidence fusion. Scan JSON includes `source_guess.key`, `source_guess.family`, and source-specific `next_checks` when metadata, sidecar, or direct-text evidence names a likely tool. For files with stripped metadata, add a local sidecar such as `image.png.source.json` with fields like `tool`, `provider`, `model`, and `prompt_id`; Deepfake Lens will treat that as provenance evidence without uploading anything.

`content-provenance` inspects local C2PA/Content Credentials/SynthID evidence without uploading files. It reports `verified` only when a configured local official verifier command returns a positive result with raw output hashes. Imported sidecars can preserve sidecar, payload, command, and raw-output hashes for audit context, but a sidecar that merely says `verifier=c2patool` and `verified=true` stays `present_unverified` with `limitation_code=imported_sidecar_not_trust_verification`. SynthID metadata is reported as a provider-scoped signal, but `watermark_verification.status` remains `unsupported` or `missing` until a trusted local provider verifier is wired in. `scan` JSON includes the same `content_provenance` block per image so provenance evidence stays separate from pixel/model inference.

The provenance report now keeps verifier evidence separate from passive metadata hints in `verification_evidence`. Sidecar rows include `sidecar_sha256`, `payload_sha256`, optional raw verifier hashes, and a limitation code; official verifier rows include redacted `command`, `command_sha256`, `raw_output_sha256`, `payload_sha256`, `verifier_version`, `provider_scope`, `trusted_signer_status`, `signer`, `tool_or_model`, `digital_source_type`, `absence_limitation`, `limitation_code`, and status. A missing verifier returns `unsupported` with `limitation_code: verifier_missing`, and a missing or negative watermark never proves human origin. Treat L5 wording as limited to the verified provenance/watermark lane only, not to the whole media authenticity question.

Every image result also includes `result.explanation` with three separate sections: `provenance`, `pixel_forensic`, and `model_inference`. Each section carries its own confidence, supporting signals, limitations, and next checks so a reviewer can see whether a conclusion came from local metadata/provenance, pixel-level forensic features, or a model/source-attribution profile. Treat those sections as an evidence map, not as independent proof of a specific generator.

## Finding The Generator

Deepfake Lens now treats exact generator attribution as a layered evidence problem:

1. Verified provenance first: C2PA/Content Credentials or official verifier sidecars can name the tool/provider when the trust chain is valid.
2. Provider watermark next: SynthID/OpenAI/other provider watermark verifier results are strong for the provider family, but absence of a watermark is not proof of human origin.
3. Embedded workflow metadata: ComfyUI, A1111, Stable Diffusion, NovelAI, checkpoint hash, seed, sampler, CFG, and LoRA fields can identify local workflows, but unsigned metadata is spoofable.
4. Platform context: Midjourney, Runway, Kling, Luma, Pika, and similar services often require project/job exports or `.source.json` sidecars because shared files may have little metadata.
5. Pixel/retrieval attribution: `source-train`, `source-eval`, `source-robustness`, LIDA/FSD-style profiles, and gallery retrieval can produce closed-set source hints after held-out validation.
6. Video attribution: extract frames, aggregate frame scores, check temporal consistency, and keep audio/lip-sync/visible watermark evidence separate from exact model naming.
7. Claim policy: promote only to the highest evidence-supported claim level and reject unknown sources instead of forcing every file into a known generator.

`claim-policy` reads local scan, eval/holdout, source-eval, model-card, and benchmark artifacts and writes both the existing highest supported policy level (`none`, `local_smoke`, `ai_detection`, `source_hint`, `source_attribution`, or `provenance_verified`) and a `claim_strength` object. The JSON result also surfaces `claim_level`, `evidence_basis`, `limitations`, and `recommended_wording` so CLI, report, and web callers can use the same wording contract. `claim_strength.level` is the report wording gate:

| Level | Meaning | Required evidence |
| --- | --- | --- |
| `L0` | 판단 보류 | No useful local evidence. |
| `L1` | 실험적 단서 | Local artifact or weak single-lane signal only. |
| `L2` | 내부 선별용 의심 | Useful triage suspicion, but no strict held-out claim artifact. |
| `L3` | 보정된 벤치마크 기반 의심 | Non-overlapping held-out eval, at least 100 samples with 50 positive/50 negative, FPR <= 0.10, AUROC/AP >= 0.75, and artifact SHA-256 evidence. |
| `L5` | 법적/감정 수준 | Not a product claim; only external forensic/provenance verification guidance. |

It blocks exact-generator/source claims when evidence is only metadata, unverified provenance, pixel-only inference without held-out validation, an unready model card, resubstitution metrics, or weak held-out source-eval quality such as low top-1 accuracy, too few samples, high open-set false attribution, or poor calibration. Same-run auto-threshold metrics and raw `--eval-json` files stay local-triage evidence; use `calibrate --split val --eval-split test --holdout-report-out ...` plus `claim-policy --holdout-report ...` before using benchmark-backed lane wording. When `calibrate --claim-artifact-dir` is used with `--eval-split`, omitted `--eval-out` and `--holdout-report-out` files are written into that artifact directory by default so the SHA manifest can be release-checked.

`repro-package` records a reproducibility envelope for any local run: run id, command, git commit/dirty status, Python/platform details, input/config/model hashes, artifact hashes, and a combined config hash. It records checksums only, not file contents.

`red-team` writes a local attack/check suite for metadata spoofing, source sidecar poisoning, C2PA stripped/tampered placeholders, corrupt/tiny images, and train/eval leakage. It is a defensive QA artifact: the expected result is conservative reporting, clear limitations, and no crash or exact-source proof claim from spoofable metadata alone.

## Pixel-Only Source Attribution Baseline

`source-train` builds a no-dependency, local centroid baseline from image records whose manifest has `source_label`. It uses low-bit, residual, luminance, block-boundary, and channel-statistics features and writes a JSON model profile that `scan --model-path`, `models --check-profile`, `eval`, `benchmark`, and `fusion` can reuse through the normal model adapter path.

This is intentionally a closed-set baseline. It can compare against labels seen in the reviewed manifest, such as `real-camera`, `flux-bfl`, `ideogram`, or `openai-gpt-image-dalle-sora`; it must not be presented as proof that an arbitrary stripped image came from a specific generator. The profile and `source-eval` report include an unknown/reject policy: if top similarity or top-vs-runner-up margin falls below calibration thresholds, the source is rejected as unknown instead of being forced into a known class.

`source-train` writes `ready` and `ready_blockers`. Profiles are only ready when they include `real-camera` plus at least two AI source classes after `min_class_count` filtering; unready profiles fail closed in `scan --model-path`, `models --check-profile`, and other adapter paths instead of emitting source claims. Use `source-train --split train` and `source-eval --split test` or `source-eval --holdout-manifest holdout.json` to separate fitting from validation. `source-eval` flags resubstitution when it evaluates against the training manifest/root and writes an `overfit_indicator`; treat same-data metrics as a smoke check, not claimable validation.

`source-eval` writes source-class metrics, top-1/top-3 accuracy, macro accuracy, mean confidence, classified rate, per-source reject rates, a confusion table, readiness metadata, evaluation-scope warnings, centroid matches, privacy-safe nearest prototype evidence, open-set metrics, unknown-source behavior, calibration metrics, and `heldout_claim_gate`. Prototype evidence exposes `path_hash`/`basename` instead of raw local paths. Records whose `source_label` is absent from the trained classes count as unseen generators; `open_set_unknown_precision`, `open_set_unknown_recall`, and `open_set_false_attribution_rate` show whether the model rejects them as unknown or falsely maps them to a known source. `calibration_metrics` adds source ECE, Brier score, reliability bins, and threshold-based abstention coverage/accuracy. A plain held-out source-eval without a robustness transform report has `heldout_claim_gate.max_allowed_claim="source_hint"` even when top-1/open-set/calibration metrics look good. `source-robustness` writes a no-dependency variant plan and, when transformed folders such as `jpeg_q75`, `resize_50`, `center_crop_90`, `gaussian_blur_light`, `screenshot`, or `social_recompress` exist, measures per-transform source-attribution drops and refreshes `heldout_claim_gate`. Use it after every dataset or feature change before trusting source labels in scan output.

## Implementation Map

The next-stage plan is implemented as local-first commands and adapters:

1. Dataset preparation: `collect` writes a real/AI source collection plan; `datasets` lists public/requestable dataset sources found through research, with modality, access, license, acquisition notes, machine-readable asset inventory fields for URL/license/checksum/version-or-date/citation/local path/redistribution/install mode/commercial-use status, optional lightweight URL/local-reference verification, optional acquisition-readiness plans that track terms, license, checksum, manifest, audit, split, provenance, label-review, and benchmark gates, a benchmark scaffold/support matrix that separates `comes_out` sources from request/watchlist `does_not_come_out` sources, and an NTIRE-style 42-cell generator-group/transform matrix for robustness artifacts and scoring; `dataset` discovers `ai`, `edited`, and `real` folder labels, including public folder markers such as `0_real` and `1_fake`, writes a v3 manifest with generator/license/dimension fields plus closed-set `source_label`, `source_family`, and `source_confidence` fields for future pixel-only source attribution, can emit the canonical ground-truth schema, can add per-record SHA-256 fingerprints, can write a whole-root `checksums.sha256`, writes an audit with exact and perceptual split-leakage plus metadata/source-label coverage checks, plans deterministic splits, emits a provenance report, and emits a robustness transform plan. `dataset-import --preset auto|mirage|aigc|ntire|synthbuster|generic` converts CSV/JSON rows into the canonical manifest, maps common fields such as `image_name`, `target`, `is_fake`, `model`, and `generator`, prefers official CSV/JSON labels over folder inference, and manifest files can be reused by downstream commands with `--manifest`.
2. Evaluation runner: `eval` reports threshold, threshold source, recommended calibration threshold, metrics at the active, initial, and recommended thresholds, operating points, score distributions, calibration readiness, split filters, pixel coverage/runtime warnings, accuracy, precision, recall, false-positive rate, AUROC, average precision, TPR@FPR, expected calibration error, confusion counts, false-positive/false-negative case files, benchmark HTML, source-attribution coverage, per-source and per-`source_label` metrics, per-generator calibration hints, review JSONL, heatmap overlay HTML, and localization benchmark JSON. `--auto-threshold --target-fpr 0.05` applies the run's recommended threshold to predictions and can write it with `--calibration-out`; treat same-run auto threshold as calibration evidence, not held-out proof. `--split test` evaluates only a declared split. `eval` and `benchmark` accept `--manifest`, `benchmark` compares multiple pixel modes and model profiles in one matrix with smoke/claimable gates, and `benchmark-suite` repeats and aggregates the matrix across multiple roots.
3. Calibration and fusion: `calibrate` writes a versioned threshold profile targeting a requested false-positive rate, can include `--model-path`, `--manifest`, and `--split`, and `--report-out` writes per-source metrics, confusion, case summary, source-attribution coverage, and calibration-quality metrics. `--eval-split test --eval-out holdout-eval.json --holdout-report-out holdout-report.json` fits the threshold on the calibration split and immediately applies it to a non-overlapping test split with `threshold_source=holdout_calibration`. `fusion --optimize-weights` searches a small local weight grid for metadata/pixel/external-model/source fusion, records component coverage, and `scan`, `eval`, and `benchmark` accept `--fusion-profile`. Fusion output includes `explanation.fusion_policy` with per-signal contributions, per-signal claim ceilings, overall claim ceiling, conflicts, and limitations. Official verifier-positive C2PA/SynthID provenance can carry an L5 provenance claim for that specific verified signal, while passive pixel/model/audio signals keep their own lower ceilings. Missing metadata is never treated as proof, and real-camera metadata or non-synthetic verified provenance that conflicts with a high passive-model score sets `content_class=review_needed` instead of hiding either side.
4. Pretrained and local detector adapters: `--model-path` accepts JSON score profiles, sidecar profiles, direct `.onnx`/`.pt`/`.pth`/`.torchscript` paths, JSON runtime profiles for optional ONNX/TorchScript inference, trusted external-command profiles for official repositories, FSD-style source-attribution profiles, Hugging Face image/audio-classification profiles that fail closed unless the model is local/cached, researched audio detector/watermark profiles, the local `deepfake-lens-pixel-detector-v1` profile from `train-detector`, and weighted model-stack profiles. ONNX/TorchScript profiles can map multi-class outputs with `positive_indices`, `negative_indices`, and `output_labels`, so a source detector can sum AI classes while still exposing the top generator label. Nonescape `.safetensors` checkpoints can be wrapped by `scripts/nonescape_score.py` through an explicit trusted external-command profile when the local torch/torchvision/safetensors runtime is installed. `models --profile-out` scaffolds AIDE/AI-Source-Detector/Nonescape/DDA/SPAI/LIDA/D3QE/CLIDE/Dual-Path/FSD/HF profiles, `models --profile-pack-dir` writes those profile scaffolds plus strong-open-detectors, hf-local-cached, source-attribution, and autoregressive-specialist stack profiles, and `models --audio-profile-out`/`--audio-profile-pack-dir` write WavLM, wav2vec, DeepFense, SONAR, WaveSP-Net, AudioSeal, and HAVIC audio scaffolds. Every scaffold carries `readiness.fail_closed`, `required_evidence`, `fail_closed_checks`, `asset_inventory_schema`, and asset inventory validation with `bundled`, `user-provided`, `manual-gated`, `dry-run-only`, and `unsupported` install-mode distinctions. `models --check-profile` validates fail-closed image/video profile behavior, audio profiles fail closed through the `audio` probe when local weights or trusted external commands are missing, `models --stack-out` writes ensemble profiles, `models --adapter-plan-out` writes the checkpoint/license/benchmark handoff, `models --adapter-matrix-out` writes all current candidate plans, `models --validation-suite-out` writes executable adapter validation commands, and `models --zero-shot-plan-out` compares executable profiles and watchlist candidates with status, runtime, speed, license, checkpoint, readiness, inventory status, and zero-shot benchmark commands.
5. Training baseline: `train` creates a portable threshold model from local scores until verified neural checkpoints are available. `train-detector` creates a dependency-light local pixel detector profile by fitting AI/real pixel centroids from a training split and calibrating its threshold. `source-train` creates a local pixel-only closed-set source-attribution profile from `source_label`, and package-level trainers accept reviewed/imported manifests with `--manifest` plus split filters where applicable. `source-eval` writes source-class metrics, confusion, and unknown/reject rates. `train-neural-plan` writes the ConvNeXt/ONNX training handoff plan with `source_label_counts`, image-only `image_source_label_counts`, source-family counts, and a source-attribution readiness block. The standalone repository does not bundle heavyweight PyTorch experiment scripts by default.
6. Patch/localization: `--pixel deep --heatmaps` writes SAFE-style PNG localization heatmaps; `eval --localization` compares generated heatmaps to `.mask.png` sidecars and reports mean IoU/Dice. `eval --patch-manifest-out` and `localization-patches` turn top suspicious tiles into a JSON/HTML patch manifest for review and hard-example mining. `tiles` runs a higher-resolution tile map for a single image.
7. Source attribution, content class, provenance, and forensic context: JSON separates `ai_score`, `source_guess`, `source_attribution_label`, `content_class`, `content_provenance`, `file_integrity`, `timeline_consistency`, `software_traces`, `video_metadata`, and `evidence_panel`. `scan` records SHA-256/MD5/BLAKE2b hashes, local custody notes, filesystem and embedded timestamp comparisons, known editor/export traces, and `ffprobe` container metadata for supported videos. `ai-sources` exposes the source registry for image/video/text tools, including OpenAI GPT Image/DALL-E/Sora, Google Imagen/Gemini/Veo, Flux, Midjourney/Niji, Adobe Firefly, Runway, Kling, Luma, Pika, Ideogram, Recraft, Canva, NovelAI, Grok/xAI, Claude, DeepSeek, Qwen, Copilot, Perplexity, and Meta AI/Llama. `ai-sources --methods` exposes the generator-finding plan so the operator can see which evidence path supports a source hint and where exact claims must stop. Metadata, source sidecars, Content Credentials/C2PA sidecars, SynthID metadata, and direct text mentions can populate these evidence blocks; dataset manifests store `source_label` as the closed-set training target for `source-train` pixel-only attribution, and the resulting profile can flow into `scan --model-path` with `source_confidence`, `source_scores`, `source_top_matches`, `source_prototype_matches`, and `source_unknown_reason`. `source-eval` now emits `source_claim_policy`, `source_thresholds`, `open_set_gate`, and per-row `source_decision` values (`known_source_candidate`, `unknown_open_set`, `insufficient_evidence`). Each row includes `claim_wording`, `top_candidates` with score/threshold/evidence basis/caveat, and wording that frames generator names as model estimates only. Open-set samples that are forced into a known generator fail `open_set_gate` with explicit blockers instead of being silently counted as a successful attribution. HTML reports, CSV exports, and the local web comparison payload expose those fields separately from metadata/source-registry hints. Optional FSD/external-command payloads can still provide open-set `source`, `source_confidence`, and `source_scores`.
8. Large scans and performance: `--cache`, `--resume`, `--checkpoint-every`, `--workers`, `--dedupe`, `--hash-db`, `--max-file-bytes`, `--per-file-timeout-seconds`, `--audio-max-analysis-seconds`, `--progress`, `--progress-jsonl`, and `--job-manifest-out` support resumable scans with duplicate, oversize, timeout, and long-audio handling. Parallel scans now checkpoint cache/progress as chunks finish instead of waiting for the whole worker pool, and a timed-out file is recorded as `timeout_review_needed` or `timeout_unsupported` while the batch continues. Resume cache keys include SHA-256 content hashes plus resource-bound options, and cached rows expose `resume_status="skipped_cached_hash"` in JSON reports. `scan-plan` writes path-list shards and resumable commands for very large folders, including max file size, timeout, audio-window, worker, cache, and progress options. `scan --path-list` runs one shard, invalid JSONL path-list rows fail with exit code 4, `scan-status` summarizes progress/cache/result state, `scan-merge` combines shard JSON reports, and `perf --pixel-modes --worker-counts --runs` writes files/sec, media duration/sec, timeout count, skipped count, cache-hit, and duplicate-rate metrics for local tuning.
9. Local web app: `web` starts a localhost-only UI/API with an in-memory job queue, escaped table rendering, recursive/dedupe/resumable scans, `--path-list` shard scans, cache/progress/status fields, large-scan planning, shard result merging, temporal consistency reports, model/fusion profile fields, result save/reopen, model comparison, risk filtering, source-attribution/content-class/forensic-evidence fields, summary counters, and heatmap preview serving constrained to the scanned folder. `/api/schema` documents scan/status/result/job endpoints and the local-only/exit-code operator contract for automation.
10. Reports and feedback: `--html-out` and `--pdf-out` write review artifacts with optional `--redact-paths`; `--mixed-json-out` writes an image/text folder summary; `deepfake_lens.text` exposes separated text-detector analysis helpers; `report` JSON now includes `schema`, per-file `file_evidence` rows with SHA-256, media kind, evidence classes, claim level, threshold basis, model/profile version, limitations, and reproduce command, plus an `evidence_package_manifest` that hashes derived artifacts while excluding source media unless `--include-original-media` is passed; `eval --case-html-out` and `--case-review-jsonl-out` write false-positive/false-negative review packs with heatmaps, review status, and note fields; `hard-examples` mines eval/source-eval artifacts for false positives, false negatives, source confusions, low-confidence/unknown rows, active-learning rows, per-row `retest_command`, and next source-sample recommendations, then can write a separate hard-regression manifest, compare previously failed hashes against `--current-eval`, reject `--public-pack` output with `missing_license_or_permission`, and emit `release_gate.status=blocked` when a hard-example hash appears in train/calibration/held-out manifests; `review` converts edited review JSONL into feedback JSON, reviewed training manifest, CSV, and HTML so confirmed misses and label corrections can feed calibration/training loops through `--manifest`; `benchmark --html-out` writes an integrated matrix report.
11. Security/privacy: `security` writes a local-only guardrail report and `red-team` writes spoofing, poisoning, provenance-tamper, corrupt/tiny-file, and leakage checks for defensive QA. The security report includes a `local_first_dependency_check` proving the core package keeps only Pillow as a minimal local pixel dependency, scan/eval/train avoid unexpected outbound network markers, and external commands stay opt-in. Network calls are not used by scan/eval/train, symlink following is opt-in, oversize files can be skipped, report paths can be redacted, case values are escaped, job scans stay local, and the pilot web server accepts loopback binding only.
12. Release prep: `model-card` writes JSON/Markdown model/data cards from model, source-eval, benchmark, and manifest artifacts, including allowed claims, forbidden claims, required evidence, readiness, resubstitution, open-set, and calibration summaries. `claim-policy` enforces the claim ladder from no claim through verified provenance and blocks unsupported source claims before release language is written. `dataset-validate` proves manifests are explicit and non-leaking before benchmark evidence is accepted. `content-provenance` records local verifier/provenance evidence separately from pixel/model inference. `repro-package` records run id, command, git/environment state, input/config hashes, artifact hashes, and a combined config hash for reproducibility bundles. `release` writes local-smoke and model-release readiness flags, validates enabled profile inventories for source URL, license, and checksum evidence, writes pipx install check, and writes release artifact bundle. `readiness` combines release, scan, benchmark, claim-policy, security, source, audio, video, web smoke, quality, and metric-delta artifacts into the bounded final readiness decision; `.github/workflows/deepfake-lens.yml` runs Ruff static checks through `scripts/quality_gate.py`, compile, unit tests, web smoke, schema/audit/provenance, registry/adapter-plan/matrix/validation-suite, calibration report, fusion, benchmark, case-review, mixed scan, perf, and CLI help checks. Static import/lint cleanup follows `docs/deepfake-lens-quality-spec.md`, including tool discovery, import sweeps, worktree residue audits, web smoke artifacts, and explicit claim-boundary reporting. The top-level `ready` flag remains false until a benchmark artifact contains at least one claimable non-empty model profile row and any enabled profile has complete inventory evidence.

Current release command inventory:

```sh
python -m deepfake_lens dataset-validate artifacts/manifest.json --root fixtures/deepfake-lens-sample --out artifacts/manifest-validation.json
python -m deepfake_lens content-provenance fixtures/deepfake-lens-sample --out artifacts/content-provenance.json
python -m deepfake_lens benchmark fixtures/deepfake-lens-sample --manifest artifacts/manifest.json --pixel-modes off --fusion-profile artifacts/fusion-profile.json --calibration artifacts/calibration.json --json-out artifacts/benchmark.json --md-out artifacts/benchmark.md --html-out artifacts/benchmark.html
python -m deepfake_lens claim-policy --scan-json artifacts/scan.json --eval-json artifacts/holdout-eval.json --holdout-report artifacts/holdout-report.json --source-eval artifacts/source-attribution-eval.json --model-card artifacts/model-card.json --benchmark artifacts/benchmark.json --out artifacts/claim-policy.json --md-out artifacts/claim-policy.md --claim-artifact-dir artifacts/claim-strength/release
python -m deepfake_lens release --out artifacts/release-check.json --pipx-check-out artifacts/pipx-check.json --bundle-dir artifacts/release-bundle
python -m deepfake_lens readiness --release-json artifacts/release-check.json --scan-json artifacts/scan.json --benchmark-json artifacts/benchmark.json --claim-policy-json artifacts/claim-policy.json --security-json artifacts/security-check.json --source-eval-json artifacts/source-attribution-eval.json --audio-json artifacts/audio-benchmark.json --video-json artifacts/video-benchmark.json --web-smoke-json artifacts/web-smoke.json --quality-json artifacts/quality-gate.json --metric-delta-json artifacts/metric-delta.json --out artifacts/readiness.json --md-out artifacts/readiness.md
```

Current public validation supports local pilot review wording only. The lightweight release-gate smoke bundle in `docs/deepfake-lens-benchmark-reproduction-guide.md` is the current no-download command set for bounded image/video/audio/provenance/failure-loop/claim-policy/readiness verification.

The current headed GUI QA command is implemented by
`scripts/deepfake_completeness_bundle.py`:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" python scripts/deepfake_completeness_bundle.py --folder fixtures/deepfake-lens-sample --out artifacts/quality-gate/completeness-uplift-20260627 --evidence-root .omo/evidence/deepfake-lens-completeness-uplift-20260627 --headed-browser
```

Because T9 is still task-owned in the gap-closure plan, treat that command as a
rerunnable local GUI QA path and require fresh per-viewport artifacts before
citing it as accepted headed-browser evidence.

Current allowed operator claim: local evidence-bound pilot only. Image-lane benchmark wording is limited to documented held-out artifacts that pass current gates; the bundled fixture/tiny manual holdout stays local triage evidence. Video and audio stay sample-only until their held-out lane counts and metrics pass. Source output remains `source_hint` unless known-source and W7 gates pass. Provenance remains neutral, unsupported, or import/offline-fixture-only unless official verifier evidence is configured. Public benchmark farm validation attempts are replay/accounting/failure/cap/trend evidence, not detector uplift.

## Dataset And Benchmark Workflow

Folder labels are inferred from path segments:

- Positive: `ai`, `fake`, `synthetic`, `generated`, `edited`, `deepfake`, `1_fake`, `aigc`
- Negative: `real`, `human`, `camera`, `authentic`, `original`, `0_real`
- Splits: `train`, `val`, `valid`, `validation`, `test`

`dataset-fetch --source aigc` downloads a bounded, reproducible Hugging Face AIGC-Detection-Benchmark rows slice into local files and writes `aigc_rows.csv` for `dataset-import`. `dataset-fetch --source defactify` downloads Defactify/MS COCOAI image rows, maps `Label_A` to real/AI labels, maps `Label_B` to `Real`, `SD21`, `SDXL`, `SD3`, `DALLE3`, or `Midjourney6`, and writes `defactify_rows.csv`. `dataset-fetch --source forgespectrum` downloads ForgeSpectrum image rows, infers real/fake labels from the upstream image path, keeps the path-derived generator folder, and writes `forgespectrum_rows.csv`; use small row counts because the public endpoint can rate-limit. `dataset-fetch --source project1` bypasses the failing rows API by downloading the public `processed.zip`, extracting bounded labeled `train` or `val` rows, and writing `project1_rows.csv`. `dataset-fetch --source x-aigd` downloads X-AIGD labeled AI-positive rows with generator, UID, and artifact labels; pair it with a real-negative source before using it for binary detector training. `dataset-fetch --source avgen-video` downloads bounded AVGen-Bench `.mp4` samples by model folder, writes `avgen_video_rows.csv`, and writes a `.source.json` sidecar beside each video with the upstream path, SHA-256 hash, provider/model label, and source-family fields. Its default model selector covers `Kling_2.6`, `LTX-2.3`, `LTX-2`, `MOVA_360p_Emu3.5`, `MOVA_360p_NanoBanana_2`, `Ovi_11`, `Seedance_1.5_pro`, `Seedance_2`, `Sora_2`, `Veo_3.1_fast`, `Veo_3.1_quality`, `Wan_2.2_HunyuanVideo-Foley`, and `Wan_2.6`; use `--models` to narrow the sample. Its default category selector is `animals,cooking,sports`, and multi-sample fetches rotate across categories before taking additional files from the same category. `video --video-report-out` now combines the maximum frame detector score with a local temporal residual baseline, so very smooth, near-static, or unusually compact frame-to-frame motion can be reported even when individual frames are below threshold. Raw frame pixel scores remain diagnostic only until calibrated against larger real-video negatives. Treat this as smoke evidence only; release claims still require held-out benchmark artifacts and model-backed detector profiles. Evaluation and calibration intentionally ignore dataset filenames/folder names as detector evidence so labels such as `1_fake` or generator directories cannot leak into the score.

Recommended sequence:

```sh
python -m deepfake_lens datasets --json-out artifacts/dataset-sources.json --md-out artifacts/dataset-sources.md --verify --verify-out artifacts/dataset-source-verification.json --acquisition-plan-out artifacts/dataset-acquisition-plan.json --acquisition-md-out artifacts/dataset-acquisition-plan.md --benchmark-scaffold-out artifacts/benchmark-scaffold.json --support-matrix-md-out artifacts/support-matrix.md --ntire-matrix-out artifacts/ntire-matrix.json --ntire-matrix-md-out artifacts/ntire-matrix.md
python -m deepfake_lens ai-sources --json-out artifacts/ai-source-profiles.json --md-out artifacts/ai-source-profiles.md
python -m deepfake_lens ai-sources --methods --json-out artifacts/ai-source-methods.json --md-out artifacts/ai-source-methods.md
python -m deepfake_lens content-provenance data/raw --out artifacts/content-provenance.json
python -m deepfake_lens red-team data/raw --out artifacts/redteam.json --md-out artifacts/redteam.md
python -m deepfake_lens collect data/raw --out artifacts/collection-plan.json
python -m deepfake_lens dataset-fetch --source aigc --rows 100 --out-root data/raw/aigc-smoke --summary-out artifacts/aigc-fetch.json
python -m deepfake_lens dataset-fetch --source defactify --split validation --rows 120 --out-root data/raw/defactify-smoke --summary-out artifacts/defactify-fetch.json
python -m deepfake_lens dataset-fetch --source forgespectrum --split test --rows 40 --out-root data/raw/forgespectrum-smoke --summary-out artifacts/forgespectrum-fetch.json
python -m deepfake_lens dataset-fetch --source project1 --split val --rows 100 --out-root data/raw/project1-smoke --summary-out artifacts/project1-fetch.json
python -m deepfake_lens dataset-fetch --source x-aigd --split labeled_test --rows 25 --out-root data/raw/x-aigd-smoke --summary-out artifacts/x-aigd-fetch.json
python -m deepfake_lens dataset-fetch --source avgen-video --categories animals,cooking,sports --per-model 3 --out-root data/raw/avgen-video-smoke --summary-out artifacts/avgen-fetch.json
python -m deepfake_lens video data/raw/avgen-video-smoke --out artifacts/avgen-video-plan.json --frame-root artifacts/avgen-frames --extract --manifest-out artifacts/avgen-video-frame-manifest.json --eval-out artifacts/avgen-video-frame-eval.json --video-report-out artifacts/avgen-video-report.json --temporal-out artifacts/avgen-temporal.json --pixel deep
python -m deepfake_lens dataset-import data/raw/aigc-smoke/aigc_rows.csv --root data/raw/aigc-smoke --preset aigc --out artifacts/aigc-manifest.json
python -m deepfake_lens dataset data/raw --manifest-out artifacts/manifest.json --schema-out artifacts/schema.json --fingerprints --checksum-out artifacts/checksums.sha256 --audit-out artifacts/audit.json --provenance-json-out artifacts/provenance.json --split-out artifacts/split.json --robustness-out artifacts/robustness-plan.json
python -m deepfake_lens dataset-import data/raw/ntire-labels.csv --root data/raw/ntire --preset ntire --out artifacts/ntire-manifest.json
python -m deepfake_lens eval data/raw --manifest artifacts/manifest.json --pixel deep --localization --heatmap-dir artifacts/heatmaps --json-out artifacts/eval.json --html-out artifacts/eval.html --case-html-out artifacts/cases.html --case-review-jsonl-out artifacts/review.jsonl --overlay-html-out artifacts/overlay.html --localization-benchmark-out artifacts/localization.json --patch-manifest-out artifacts/patches.json --patch-html-out artifacts/patches.html --false-positive-out artifacts/fp.jsonl --false-negative-out artifacts/fn.jsonl
python -m deepfake_lens train-detector data/raw --manifest artifacts/manifest.json --split train --target-fpr 0.05 --out artifacts/local-pixel-detector.json --eval-split test --eval-out artifacts/local-pixel-detector-eval.json
python -m deepfake_lens calibrate data/raw --manifest artifacts/manifest.json --pixel off --model-path artifacts/local-pixel-detector.json --split val --eval-split test --target-fpr 0.05 --out artifacts/local-pixel-calibration.json --eval-out artifacts/local-pixel-holdout-eval.json --holdout-report-out artifacts/local-pixel-holdout-report.json
python -m deepfake_lens eval data/raw/aigc-smoke --manifest artifacts/aigc-manifest.json --pixel deep --json-out artifacts/aigc-eval.json
python -m deepfake_lens public-smoke-report --eval artifacts/aigc-eval.json --out artifacts/aigc-public-smoke.json --md-out artifacts/aigc-public-smoke.md
python -m deepfake_lens hard-examples --eval artifacts/eval.json --source-eval artifacts/source-attribution-eval.json --current-eval artifacts/current-eval.json --train-manifest artifacts/train-manifest.json --out artifacts/hard-examples.json --manifest-out artifacts/hard-manifest.json --md-out artifacts/hard-examples.md --label-source public-benchmark --license CC-BY-4.0 --source-permission redistribution_allowed
python -m deepfake_lens localization-patches artifacts/eval.json --out artifacts/patches-from-eval.json --html-out artifacts/patches-from-eval.html
python -m deepfake_lens review artifacts/review.jsonl --root data/raw --out artifacts/review-feedback.json --manifest-out artifacts/review-manifest.json --csv-out artifacts/review-feedback.csv --html-out artifacts/review-feedback.html
python -m deepfake_lens calibrate data/raw --manifest artifacts/review-manifest.json --pixel deep --model-path artifacts/detector-stack.json --target-fpr 0.05 --out artifacts/calibration.json --report-out artifacts/calibration-report.json
python -m deepfake_lens train data/raw --manifest artifacts/review-manifest.json --pixel deep --target-fpr 0.05 --out artifacts/portable-threshold.model.json
python -m deepfake_lens source-train data/raw --manifest artifacts/review-manifest.json --out artifacts/source-attribution.model.json
python -m deepfake_lens source-eval data/raw --manifest artifacts/review-manifest.json --model artifacts/source-attribution.model.json --out artifacts/source-attribution-eval.json
python -m deepfake_lens source-robustness data/raw --model artifacts/source-attribution.model.json --plan-out artifacts/source-robustness-plan.json --out artifacts/source-robustness-eval.json
python -m deepfake_lens model-card --model artifacts/source-attribution.model.json --source-eval artifacts/source-attribution-eval.json --manifest artifacts/review-manifest.json --out artifacts/model-card.json --md-out artifacts/model-card.md
python -m deepfake_lens scan data/raw --recursive --model-path artifacts/source-attribution.model.json --json-out artifacts/source-attribution-scan.json --format json
python -m deepfake_lens benchmark data/raw --manifest artifacts/review-manifest.json --pixel-modes off,fast,deep --json-out artifacts/benchmark.json --md-out artifacts/benchmark.md
python -m deepfake_lens fusion data/raw --manifest artifacts/review-manifest.json --pixel deep --model-path artifacts/aide-profile.json --target-fpr 0.05 --optimize-weights --out artifacts/fusion-profile.json
python -m deepfake_lens benchmark data/raw --manifest artifacts/review-manifest.json --pixel-modes off,fast,deep --fusion-profile artifacts/fusion-profile.json --localization --json-out artifacts/benchmark-fused.json --md-out artifacts/benchmark-fused.md --html-out artifacts/benchmark-fused.html
python -m deepfake_lens benchmark-suite data/raw data/holdout --pixel-modes off,fast,deep --fusion-profile artifacts/fusion-profile.json --out artifacts/benchmark-suite.json
python -m deepfake_lens scan data/raw --recursive --resume --checkpoint-every 25 --json-out artifacts/scan.json --progress-jsonl artifacts/progress.jsonl --job-manifest-out artifacts/scan-job.json --mixed-json-out artifacts/mixed-report.json --format json
python -m deepfake_lens scan-plan data/raw --recursive --chunk-size 1000 --chunk-dir artifacts/scan-chunks --out artifacts/large-scan-plan.json
python -m deepfake_lens scan data/raw --path-list artifacts/scan-chunks/chunk-0001.paths --cache artifacts/scan-chunks/cache/chunk-0001.cache.json --checkpoint-every 25 --progress-jsonl artifacts/scan-chunks/progress/chunk-0001.progress.jsonl --json-out artifacts/scan-chunks/results/chunk-0001.scan.json --format json
python -m deepfake_lens scan-status --progress-jsonl artifacts/scan-chunks/progress/chunk-0001.progress.jsonl --cache artifacts/scan-chunks/cache/chunk-0001.cache.json --scan-json artifacts/scan-chunks/results/chunk-0001.scan.json --out artifacts/scan-chunks/chunk-0001.status.json
python -m deepfake_lens scan-merge artifacts/scan-chunks/results/*.scan.json --out artifacts/scan-chunks/merged-scan.json
python -m deepfake_lens temporal artifacts/scan.json --out artifacts/temporal-consistency.json
python -m deepfake_lens perf data/raw --pixel-modes off,fast,deep --worker-counts 1,4 --runs 3 --cache artifacts/scan-cache.json --hash-db artifacts/hash-db.json --out artifacts/perf.json --md-out artifacts/perf.md
```

The robustness plan is a no-dependency manifest of variants to generate externally: JPEG quality changes, resizing, crops, light blur, screenshots, and social-media recompression. Put generated variants under folders named by transform and run `eval --robustness`.

For command smoke checks without a real benchmark, use the tiny layout fixture:

```sh
python -m deepfake_lens dataset fixtures/deepfake-lens-sample --manifest-out /tmp/dfl-manifest.json --checksum-out /tmp/dfl-checksums.sha256 --audit-out /tmp/dfl-audit.json --split-out /tmp/dfl-split.json
python -m deepfake_lens eval fixtures/deepfake-lens-sample --manifest /tmp/dfl-manifest.json --pixel deep --localization --json-out /tmp/dfl-eval.json --patch-manifest-out /tmp/dfl-patches.json
python -m deepfake_lens localization-patches /tmp/dfl-eval.json --out /tmp/dfl-patches-rebuilt.json
python -m deepfake_lens calibrate fixtures/deepfake-lens-sample --manifest /tmp/dfl-manifest.json --pixel off --out /tmp/dfl-calibration.json
python -m deepfake_lens tiles fixtures/deepfake-lens-sample/train/real/camera/sample-real.png --out /tmp/dfl-tiles.json
python -m deepfake_lens perf fixtures/deepfake-lens-sample --out /tmp/dfl-perf.json
```

## Model Registry

`models` prints detector candidates and integration notes. It can also write a local runtime profile:

```sh
python -m deepfake_lens models --candidate aide-iclr-2025 --checkpoint models/aide.onnx --profile-out artifacts/aide-profile.json
python -m deepfake_lens models --candidate ai-source-detector-onnx --checkpoint models/ai-source-detector-quantized.onnx --profile-out artifacts/ai-source-detector-profile.json
python -m deepfake_lens models --candidate capcheck-ai-image-onnx --checkpoint models/capcheck-ai-image-detection.onnx --profile-out artifacts/capcheck-onnx-profile.json
python -m deepfake_lens models --candidate smogy-ai-images-onnx --checkpoint models/smogy-ai-images-detector.onnx --profile-out artifacts/smogy-onnx-profile.json
python -m deepfake_lens models --candidate ai-vs-deepfake-real-onnx --checkpoint models/ai-vs-deepfake-real.onnx --profile-out artifacts/ai-vs-deepfake-real-profile.json
python -m deepfake_lens models --candidate nonescape-2026 --checkpoint models/nonescape-mini-v0.onnx --profile-out artifacts/nonescape-profile.json
python -m deepfake_lens models --candidate nonescape-2026 --checkpoint models/nonescape-mini-v0.safetensors --runtime external-command --allow-external-command --profile-out artifacts/nonescape-safetensors-profile.json
python -m deepfake_lens models --candidate universal-fake-detect-cvpr-2023 --runtime external-command --checkpoint models/universal-fake-detect.pth --profile-out artifacts/universal-fake-detect-profile.json
python -m deepfake_lens models --candidate spai-cvpr-2025 --runtime external-command --checkpoint models/spai.pth --allow-external-command --profile-out artifacts/spai-command-profile.json
python -m deepfake_lens models --candidate dda-neurips-2025 --runtime external-command --checkpoint models/dda.pth --allow-external-command --profile-out artifacts/dda-command-profile.json
python -m deepfake_lens models --candidate lida-cvpr-2026 --runtime external-command --checkpoint models/lida.pth --allow-external-command --profile-out artifacts/lida-command-profile.json
python -m deepfake_lens models --candidate fsd-cvpr-2025 --runtime fsd --profile-out artifacts/fsd-profile.json --check-profile artifacts/fsd-profile.json --check-image data/raw --check-out artifacts/fsd-check.json
python -m deepfake_lens models --stack-model artifacts/aide-profile.json:2 --stack-model artifacts/fsd-profile.json:1 --stack-out artifacts/detector-stack.json
python -m deepfake_lens models --profile-pack-dir artifacts/model-profiles --stack-out artifacts/hedge-stack.json
python -m deepfake_lens models --check-profile artifacts/hedge-stack.json
python -m deepfake_lens models --candidate aide-iclr-2025 --checkpoint models/aide.onnx --adapter-plan-out artifacts/aide-adapter-plan.json
python -m deepfake_lens models --adapter-matrix-out artifacts/adapter-matrix.json --validation-suite-out artifacts/adapter-validation-suite.json --validation-root data/raw
python -m deepfake_lens models --profile-pack-dir artifacts/model-profiles --checkpoint-dir models
python -m deepfake_lens models --media audio --audio-profile-pack-dir artifacts/audio-model-profiles --checkpoint-dir models
python -m deepfake_lens models --candidate wavlm-deepfake-audio-forensics-hf --audio-profile-out artifacts/wavlm-audio-profile.json --adapter-plan-out artifacts/wavlm-audio-adapter-plan.json
python -m deepfake_lens audio samples/audio.wav --model-path artifacts/wavlm-audio-profile.json --out artifacts/audio-wavlm-report.json
python -m deepfake_lens model-improve --public-smoke artifacts/aigc-public-smoke.json --source-eval artifacts/source-eval.json --out artifacts/model-improvement.json --md-out artifacts/model-improvement.md
python -m deepfake_lens scan samples --model-path artifacts/aide-profile.json
```

Image runtime profiles include a `profile_contract` with install mode, license status, checksum requirement, supported image inputs, output schema, fail-closed code, and L2 claim ceiling until local license/checksum/profile-check/calibration/held-out benchmark evidence exists. `models` candidate rows include `profile_availability_status`, `profile_availability_reason`, and `claim_ceiling`; statuses are `ready`, `available`, `gated`, `unsupported`, or `sample-only`. Optional adapters that hit missing dependencies, missing checkpoints, timeouts, malformed output, checksum mismatch, or license gates return `available=false`, neutral score/confidence, `failure_code`, `detail`, `limitations`, and `claim_ceiling=unsupported`; that is never treated as AI-positive or human-negative evidence. `models --profile-pack-dir` writes one JSON model card beside every image profile scaffold and records those paths in `profile-pack.json`. When `--profile-pack-dir` and `--stack-out` are used together without explicit `--stack-model`, `models` writes a HEDGE-style local multi-branch stack scaffold with per-component coverage, asset inventory, and fail-closed checks. `models --check-profile` can preflight that stack JSON without `--check-image`; it reads local profile metadata only, does not run external commands or model runtimes, and reports used, missing, and skipped components. For compatibility, stdout keeps the registry-shaped wrapper with the detailed result under `profile_check`, and also mirrors the fail-closed observable fields (`available`, `failure_code`, `claim_ceiling`, `components_missing`, and `components_skipped`) at top level so gates do not need to infer nested status. `benchmark` rows include `profile_id`, `claim_level`, `false_negative_rate`, and `hard_examples` so false positives and false negatives can be reviewed instead of treated as a silent aggregate metric.

Video runtime profiles additionally declare bounded frame or clip sampling, supported video extensions, and required output fields such as sampled timestamps, frame hashes, and sampling policy.

Audio runtime profiles declare supported audio containers, sample-rate expectations, bounded segment sampling, taxonomy classes, required fail-closed fields, and the L2 claim ceiling until local weights, command shape, license, checksum, calibration, and held-out ASVspoof/MLAAD/WaveFake-style evidence exist. Audio reports include codec, sample rate, duration, channels, signal features, profile evidence, taxonomy, limitations, parse errors for unsupported audio, `claim_ceiling`, `sample_counts`, and `codec_notes`. Audio benchmark rows include `equal_error_rate`, `spoof_metrics`, `threshold_operating_points`, and `audio_summary` with claim/sample/codec fields so generated speech, voice conversion, replay/spoof, edited/transcoded, bonafide/inconclusive, and unsupported outcomes stay separate. Missing optional audio model dependencies fail closed with neutral score/confidence, `failure_code`, and `claim_ceiling="unsupported"`; this is absent evidence, not a real/bonafide result.

Reference implementations and benchmark repos are tracked as submodules under `third_party/`; initialize them with `git submodule update --init --recursive` after cloning.

The current registry is research-backed and intentionally separates benchmarks from reusable checkpoints:

- [NTIRE 2026 Robust AI-Generated Image Detection in the Wild](https://arxiv.org/abs/2604.11487): robustness benchmark and challenge report for transformed real-world images.
- [AI Source Detector ONNX](https://huggingface.co/onnx-community/ai-source-detector-ONNX): executable ViT ONNX profile with stable_diffusion, midjourney, dalle, real, and other_ai labels. Deepfake Lens sums AI-positive classes into `ai_score` and exposes the top non-real class in source-attribution fields.
- [CapCheck ONNX](https://huggingface.co/onnx-community/ai-image-detection-ONNX): executable fake/real ViT baseline converted from CapCheck.
- [SMOGY ONNX](https://huggingface.co/onnx-community/SMOGY-Ai-images-detector-ONNX): executable Swin artificial/human detector; research/local-only by default because the model card lists CC-BY-NC-4.0 licensing.
- [AI vs Deepfake vs Real ONNX](https://huggingface.co/prithivMLmods/AI-vs-Deepfake-vs-Real-ONNX): executable three-class Artificial/Deepfake/Real detector for report-level manipulation type hints.
- [AIDE ICLR 2025](https://github.com/shilinyan99/AIDE): public code/checkpoints candidate for first pretrained image detector integration.
- [CO-SPY CVPR 2025](https://github.com/Megum1/CO-SPY): semantic plus artifact fusion detector and CO-SPY-Bench reference for current diffusion models.
- [B-Free CVPR 2025](https://github.com/grip-unina/B-Free): bias-free detector training recipe with robustness-oriented augmentations and recent generator data.
- [Nonescape](https://github.com/e3ntity/nonescape) / [Hugging Face weights](https://huggingface.co/e3ntity/nonescape-v0): open-source Python/JavaScript detector with full and mini safetensors weights, plus a documented mini ONNX link when available.
- [UniversalFakeDetect CVPR 2023](https://github.com/WisconsinAIVision/UniversalFakeDetect): CLIP ViT-L/14 external-command candidate for cross-generator image detection; keep optional and fail-closed until local weights, command shape, license, checksum, and held-out benchmark evidence are recorded.
- [Dual Data Alignment NeurIPS 2025](https://github.com/roy-ch/Dual-Data-Alignment): generalization-focused detector with official checkpoints, inference code, and broad public benchmark reporting.
- [HEDGE NTIRE 2026](https://arxiv.org/abs/2604.03555): heterogeneous ensemble reference for robust in-the-wild detection.
- [LoRA Pairwise Training NTIRE 2026](https://arxiv.org/abs/2604.12307): robust distorted-image training recipe reference for future local neural upgrades.
- [IVY-xDETECTOR](https://github.com/Pi3AI/Ivy-Fake): explainable image/video AIGC detector research target; keep local-only until a non-cloud checkpoint path is verified.
- [LIDA CVPR 2026](https://github.com/hongsong-wang/LIDA): retrieval-based low-bit-plane source attribution candidate.
- [D3QE ICCV 2025](https://github.com/Zhangyr2022/D3QE): autoregressive-generated image specialist for VAR, Janus-Pro, RAR, Switti, LlamaGen, and Open-MAGVIT2-style outputs.
- [CLIDE WACV 2026](https://rbetser.github.io/CLIDE/): zero-shot CLIP-likelihood direction for unseen generators.
- [MDMF 2026](https://arxiv.org/abs/2605.09296): patch-distribution micro-defect direction to watch for future localization/runtime work.
- [FIND AAAI 2026](https://ojs.aaai.org/index.php/AAAI/article/view/37547): recent diffusion detector baseline to track for optional sidecar/ONNX integration.
- [Dual-Path AI-Generated Image Detection](https://github.com/ljppp117/Dual-Path-AI-Generated-Image-Detection): patch/global detector candidate for local artifact heatmaps.
- [SPAI CVPR 2025](https://mever-team.github.io/spai/): any-resolution spectral detector candidate for high-resolution/non-square images.
- [Forensic Self-Descriptions CVPR 2025](https://github.com/ductai199x/Forensic-Self-Descriptions-CVPR25): optional source-attribution runtime candidate for open-set generator/source hints.
- [DIFC-Net 2026](https://www.mdpi.com/1424-8220/26/8/2389): diffusion-intrinsic feature research candidate.
- [AIGI-Det-Calib AAAI 2026](https://github.com/muliyangm/AIGI-Det-Calib): logit-level calibration layer for improving detector robustness without retraining.
- [Riemannian-Geometric Fingerprints ICCV 2025](https://arxiv.org/abs/2506.22802): geometric source-attribution research target.
- [MIRAGE AAAI 2026](https://ojs.aaai.org/index.php/AAAI/article/view/37421): in-the-wild benchmark/model reference for edited and manually refined AIGI.
- [Out-of-box benchmark 2026](https://researchtrend.ai/papers/2602.07814): model selection reference covering many open-source detector variants.
- [Bombek SigLIP/DINOv2 HF detector](https://huggingface.co/Bombek1/ai-image-detector-siglip-dinov2), [CapCheck AI image detector](https://huggingface.co/capcheck/ai-image-detection), and [ItsNotAI v2](https://huggingface.co/boluobobo/ItsNotAI-ai-detector-v2): local-cache Hugging Face profile candidates; Deepfake Lens will not download them during scan/eval.
- [Deepfake Detector DFD SOTA](https://huggingface.co/Arko007/deepfake-detector-dfd-sota): video detector candidate kept behind an external-command/video adapter until checkpoint, clip sampling, and video-level calibration are verified.
- [STALL video detector](https://huggingface.co/papers/2603.15026): recent training-free generated-video detection direction kept as an external-command research profile until local code and public video holdouts are verified.

`model-improve` turns an eval/public-smoke/source-eval bundle into a ranked implementation loop. It prioritizes AIDE, CO-SPY, B-Free, Nonescape, DDA, SPAI, FSD, LIDA, D3QE, CLIDE, and MDMF, writes exact profile/benchmark commands, and sets gates such as external model coverage >= 95%, public smoke recall >= 0.65 at FPR <= 0.05, and no generator group with recall 0. `eval` and `benchmark` now include `external_model_coverage`, so a profile that fails closed is visible instead of silently looking like a weak detector.

## Evidence Case Reports

Use `report` when you want a single photo, video, text file, or folder to produce a reproducible evidence bundle instead of only a scan table:

```sh
python -m deepfake_lens report suspect.png --artifact-root artifacts/case-001 --out artifacts/case-001/case.json --md-out artifacts/case-001/case.md --html-out artifacts/case-001/case.html --pixel deep --strict-redaction
python -m deepfake_lens report suspect-video.mp4 --artifact-root artifacts/video-case-001 --out artifacts/video-case-001/case.json --md-out artifacts/video-case-001/case.md --html-out artifacts/video-case-001/case.html --pixel deep --video-sample-seconds 1
```

The JSON report records the input SHA-256, size, MIME guess, local verdict, evidence cards, claim-policy decision, intermediate artifact paths, and reproducibility package. Markdown and HTML reports put the same result into a human-readable case memo. For video, the report extracts frames with local `ffmpeg`, scans the frames, records top suspicious frames, and estimates timestamps from the sampling interval.

Verdicts are intentionally bounded:

- `verified_provenance`: official local verifier sidecar supports a provenance claim.
- `likely_ai_or_manipulated`: gate-backed local evidence crosses the configured threshold.
- `suspicious`: moderate evidence exists, but not enough for the stronger label.
- `inconclusive`: the file lacks reliable local evidence.
- `likely_not_ai`: reserved for future calibrated negative evidence; absence of evidence is not used as proof.

Exact generator naming remains policy-gated. Metadata or filenames can be reported as `source_hint`; closed-set source attribution requires a ready model card plus a source-eval artifact whose `heldout_claim_gate.source_attribution_allowed=true`. That gate requires a ready model, non-overlapping held-out source-eval, open-set unknown behavior, calibration metrics, and a passing source robustness transform report.

## Video Workflow

Video support is intentionally frame-first:

```sh
python -m deepfake_lens video cases/videos --out artifacts/video-plan.json --frame-root artifacts/frames
python -m deepfake_lens video cases/videos --out artifacts/video-plan.json --frame-root artifacts/frames --extract --manifest-out artifacts/video-frame-manifest.json
python -m deepfake_lens scan artifacts/frames --recursive --pixel deep --heatmaps --json-out artifacts/frame-scan.json
python -m deepfake_lens eval artifacts/frames --manifest artifacts/video-frame-manifest.json --pixel deep --json-out artifacts/video-frame-eval.json
python -m deepfake_lens video cases/videos --out artifacts/video-plan.json --frame-root artifacts/frames --manifest-out artifacts/video-frame-manifest.json --eval-out artifacts/video-frame-eval.json --video-report-out artifacts/video-report.json --temporal-out artifacts/temporal-consistency.json --pixel deep
python -m deepfake_lens temporal artifacts/frame-scan.json --out artifacts/temporal-consistency.json
```

`scan` now treats `.mp4`, `.mov`, `.m4v`, `.avi`, `.mkv`, and `.webm` as analyzable video files for container/provenance/timeline triage. If local `ffprobe` is available, each video row includes compact format/stream metadata, software/export traces, content-provenance markers, hash values, and an evidence panel. This does not replace frame-level detection; it explains why the file is suspicious and preserves reproducible hashes while the `video` workflow below handles frame extraction and aggregation.

`--extract` requires local `ffmpeg` only when the plan contains original video files. If the target folder already contains extracted frame directories and no video container is present, the command falls back to `input_mode="existing_frame_directory"`, records `sampling_policy.strategy="existing_frame_directory"`, and marks the plan/report `claim_ceiling="sample-only"`. This fallback supports regression and triage, but it cannot prove unsampled ranges of an original video.

Video reports aggregate extracted-frame scores with `max_frame_score`, so they are useful for local triage and regression tests but should be described as a frame-level baseline until a held-out video benchmark such as FaceForensics++, Celeb-DF v2, DFDC, AV-Deepfake1M, FakeAVCeleb, or DeeperForensics-1.0 is recorded.

Video plans and reports preserve the sampling policy instead of implying a whole-video claim from one arbitrary frame. Frame plans include `max_frames_per_video`, `sample_every_seconds`, and the ffmpeg `-frames:v` bound so extraction cannot grow without limit. Frame manifests include `sample_timestamp_seconds`, `frame_sha256`, and the policy used to derive timestamps. Video-level reports include sampled timestamps, frame hashes, sampling coverage, metadata anomalies, external profile scores, top-frame hashes, limitations, and an `evidence_class` such as `generated_video`, `known_ai_below_threshold`, `real_video_flagged`, `face_swap`, `reenactment`, `edit_transcode_anomaly`, or `unsupported`. Videos with no readable extracted frames are reported as `unsupported`, not silently real.

## Neural Training Handoff

`train-neural-plan` writes a concrete training/export checklist for an external PyTorch experiment:

```sh
python -m deepfake_lens train-neural-plan data/raw --manifest artifacts/review-manifest.json --out artifacts/neural-plan.json --output-dir neural-run-001 --architecture convnext_tiny --epochs 10
```

The plan records dataset counts, expected artifacts, ONNX export location, benchmark command, and guardrails. Heavyweight PyTorch training remains an external handoff so the standalone package can keep its default dependency set small.

## Limits

This is a screening tool, not a truth engine.

- Missing metadata means `출처 단서 없음`, not human-made.
- Pixel-level scores are local heuristic ensemble scores, not calibrated probabilities from a trained foundation model.
- Research-named experts are local implementations or adapters inspired by those approaches. They are not claimed to reproduce original paper weights or benchmark scores.
- The `train` command currently produces a portable threshold model, not a deep neural checkpoint. Neural checkpoint training is an external handoff, not a bundled default dependency path.
- Exact model/checkpoint attribution is only possible when metadata contains those details.
