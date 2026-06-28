# Deepfake Lens Support Matrix

This matrix is the release-facing support statement. It should stay more conservative than experimental capability.

| Lane | Status | Evidence Required | Notes |
| --- | --- | --- | --- |
| Image screening | Supported for local/sample triage | scan JSON, calibration report, benchmark report, claim policy | Full release needs claimable benchmark rows. |
| Folder triage | Supported with bounds | mixed report, progress/status, timeout accounting | Unsupported files remain explicit rows. |
| Video frame triage | Limited | frame plan, bounded extraction, frame scan, temporal report | Requires ffmpeg availability for extraction. |
| Audio triage | Limited/sample-only | audio report, max-analysis guardrail, benchmark evidence when claiming support | Weak or absent benchmark evidence must be visible. |
| Source attribution | Limited | ready source model, non-resubstitution eval, robustness report | Do not claim exact generator without matching evidence. |
| Content provenance | Experimental | provenance report and verifier artifact | Official verifier profiles remain optional/local artifacts. |
| Web UI | Local operator UI | web smoke evidence, headed browser QA, and security check | Default binding is localhost only. First screen must show candidate-unvalidated media, verification required state, detector output requires expert review, export draft, and report not court-ready until reviewed. |
| Completeness bundle | Local QA evidence only | `quality-gate.json`, `web-smoke.json`, `worktree-audit.json`, `claim-scan.txt`, browser evidence, `cleanup-receipt.txt` | Proves rerunnable local reviewability on the fixture; detector strength did not increase. |
| External model profiles | Optional/fail-closed | source URL, license, checksum, model card, dataset card, `models --check-profile` JSON | Disabled, gated, missing-checkpoint, timeout, malformed-output, and checksum-mismatch profiles return `available=false`, neutral score/confidence, `failure_code`, and `claim_ceiling=unsupported`. |

## Readiness Status Vocabulary

Use these exact readiness status families in reports, runbooks, and release notes:

- image sample-ready/benchmark-backed: image rows need held-out positive and negative counts, FPR, recall, AUROC, AP, threshold source, metric-delta evidence, and independent review before stronger lane wording.
- video unsupported/sample-only/benchmark-backed: video rows need bounded extraction evidence, frame/clip counts, codec/sampling notes, and held-out video metrics before stronger lane wording.
- audio unsupported/sample-only/benchmark-backed: audio rows need spoof and bona fide counts, EER or FPR/FNR gates, codec/channel breakdown, and held-out audio benchmark evidence before stronger lane wording.
- source hint/source attribution blocked/ready: metadata hints are weaker than closed-set attribution; ready source attribution requires non-resubstitution source eval, open-set rejection, and source claim policy.
- provenance unavailable/present/verified: C2PA, SynthID, or provider watermark evidence is positive only when a verifier artifact is present and verified.

## Release Gate Blockers

These blocker IDs keep readiness from rising even when another artifact looks strong:

- `missing_metric_delta_evidence`: the benchmark does not show improvement or non-regression against the frozen baseline.
- `stale_benchmark_artifact`: the benchmark/readiness input is stale and must be regenerated.
- `hidden_test_leakage`: hidden-final data leaked into training, calibration, threshold selection, or readiness-raising evidence.
- `unsupported_optional_verifier_treated_as_pass`: an unavailable C2PA/SynthID/provider verifier was counted as a passing lane.

## Unsupported Public Data and Models

- `manual-gated` datasets require an operator download step and license review.
- `evaluation-only` datasets may be used only for held-out review, not training, calibration, threshold tuning, or hard-example mining.
- Gated, license-unknown, checksum-missing, timeout-prone, or disabled model profiles remain unsupported and fail closed.
