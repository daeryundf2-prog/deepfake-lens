from __future__ import annotations

import argparse

from .cli_shared import *


def add_data_parsers(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> dict[str, argparse.ArgumentParser]:
    datasets_parser = subparsers.add_parser("datasets", aliases=["dataset-sources"], help="list public/requestable dataset sources")
    datasets_parser.add_argument("--modality", choices=["image", "text", "video", "audio", "benchmark"])
    datasets_parser.add_argument("--priority", help="filter by exact priority, for example P0-core")
    datasets_parser.add_argument("--query", help="filter by key, name, fit, or download hint")
    datasets_parser.add_argument("--format", choices=["table", "json"], default="table")
    datasets_parser.add_argument("--json-out", type=Path)
    datasets_parser.add_argument("--md-out", type=Path)
    datasets_parser.add_argument("--verify", action="store_true", help="lightly verify source URLs and local references")
    datasets_parser.add_argument("--verify-out", type=Path, help="write URL/local-reference verification JSON")
    datasets_parser.add_argument("--verify-timeout", type=float, default=8.0, help="seconds per URL check")
    datasets_parser.add_argument("--verify-limit", type=int, help="verify only the first N filtered sources")
    datasets_parser.add_argument("--acquisition-plan-out", type=Path, help="write dataset acquisition readiness JSON")
    datasets_parser.add_argument("--acquisition-md-out", type=Path, help="write dataset acquisition readiness Markdown")
    datasets_parser.add_argument("--benchmark-scaffold-out", type=Path, help="write reproducible benchmark artifact scaffold JSON")
    datasets_parser.add_argument("--support-matrix-md-out", type=Path, help="write comes-out/does-not-come-out support matrix Markdown")
    datasets_parser.add_argument("--commercial-matrix-out", type=Path, help="write commercial image/video/audio/provenance dataset matrix JSON")
    datasets_parser.add_argument("--ntire-matrix-out", type=Path, help="write a 42-cell NTIRE-style generator/transform matrix JSON")
    datasets_parser.add_argument("--ntire-matrix-md-out", type=Path, help="write the NTIRE-style matrix as Markdown")
    datasets_parser.add_argument("--ntire-samples-per-cell", type=int, default=20)
    datasets_parser.add_argument("--data-root", type=Path, default=Path("data/raw"), help="local dataset root used in acquisition commands")
    datasets_parser.add_argument("--artifact-root", type=Path, default=Path("artifacts/datasets"), help="artifact root used in acquisition commands")

    ai_sources_parser = subparsers.add_parser("ai-sources", help="list AI generator/source attribution profiles")
    ai_sources_parser.add_argument("--media", choices=["image", "text", "video", "audio"], help="filter by media type")
    ai_sources_parser.add_argument("--query", help="filter by source key, label, family, or marker")
    ai_sources_parser.add_argument("--methods", action="store_true", help="list evidence methods for finding the likely generator/source")
    ai_sources_parser.add_argument("--format", choices=["table", "json"], default="table")
    ai_sources_parser.add_argument("--json-out", type=Path)
    ai_sources_parser.add_argument("--md-out", type=Path)

    content_provenance_parser = subparsers.add_parser("content-provenance", help="inspect local C2PA/Content Credentials/SynthID provenance signals")
    content_provenance_parser.add_argument("folder", type=Path)
    content_provenance_parser.add_argument("--out", type=Path, required=True)
    content_provenance_parser.add_argument("--no-recursive", action="store_true")
    content_provenance_parser.add_argument("--metadata-bytes", type=int, default=4 * 1024 * 1024)
    content_provenance_parser.add_argument("--official-verifiers", action="store_true", help="run configured official/local verifier adapters such as c2patool")
    content_provenance_parser.add_argument("--c2patool", help="path to c2patool executable (default: PATH lookup)")
    content_provenance_parser.add_argument("--watermark-command", help="trusted local watermark verifier command template; use {path} for the media file")
    content_provenance_parser.add_argument("--verifier-timeout-seconds", type=float, default=30.0)

    red_team_parser = subparsers.add_parser("red-team", help="write metadata/provenance/leakage red-team checks")
    red_team_parser.add_argument("folder", type=Path)
    red_team_parser.add_argument("--manifest", type=Path)
    red_team_parser.add_argument("--out", type=Path, required=True)
    red_team_parser.add_argument("--md-out", type=Path)

    hard_examples_parser = subparsers.add_parser("hard-examples", help="mine FP/FN/confusion cases for active learning")
    hard_examples_parser.add_argument("--eval", type=Path)
    hard_examples_parser.add_argument("--source-eval", type=Path)
    hard_examples_parser.add_argument("--current-eval", type=Path)
    hard_examples_parser.add_argument("--current-source-eval", type=Path)
    hard_examples_parser.add_argument("--train-manifest", type=Path)
    hard_examples_parser.add_argument("--calibration-manifest", type=Path)
    hard_examples_parser.add_argument("--heldout-manifest", type=Path)
    hard_examples_parser.add_argument("--out", type=Path, required=True)
    hard_examples_parser.add_argument("--manifest-out", type=Path)
    hard_examples_parser.add_argument("--md-out", type=Path)
    hard_examples_parser.add_argument("--max-cases", type=int, default=100)
    hard_examples_parser.add_argument("--public-pack", action="store_true")
    hard_examples_parser.add_argument("--label-source", default="")
    hard_examples_parser.add_argument("--license", dest="license_name", default="")
    hard_examples_parser.add_argument("--source-permission", default="")
    hard_examples_parser.add_argument("--media-type", default="")
    hard_examples_parser.add_argument("--detector-profile", default="")

    hard_regression_parser = subparsers.add_parser("hard-regression", help="write the hard-regression report from final artifacts or explicit evals")
    hard_regression_parser.add_argument("--eval", dest="eval_paths", action="append", type=Path)
    hard_regression_parser.add_argument("--source-eval", dest="source_eval_paths", action="append", type=Path)
    hard_regression_parser.add_argument("--current-eval", type=Path)
    hard_regression_parser.add_argument("--current-source-eval", type=Path)
    hard_regression_parser.add_argument("--train-manifest", type=Path)
    hard_regression_parser.add_argument("--calibration-manifest", type=Path)
    hard_regression_parser.add_argument("--heldout-manifest", type=Path)
    hard_regression_parser.add_argument("--final-root", type=Path, default=Path("artifacts/deepfake-accuracy/final"))
    hard_regression_parser.add_argument("--out", type=Path, required=True)
    hard_regression_parser.add_argument("--manifest-out", type=Path)
    hard_regression_parser.add_argument("--md-out", type=Path)
    hard_regression_parser.add_argument("--max-cases", type=int, default=100)
    hard_regression_parser.add_argument("--public-pack", action="store_true")
    hard_regression_parser.add_argument("--label-source", default="")
    hard_regression_parser.add_argument("--license", dest="license_name", default="")
    hard_regression_parser.add_argument("--source-permission", default="")
    hard_regression_parser.add_argument("--media-type", default="")
    hard_regression_parser.add_argument("--detector-profile", default="")
    hard_regression_parser.add_argument("--strict", action="store_true", help="return 2 when hard-regression blockers remain")

    claim_policy_parser = subparsers.add_parser("claim-policy", help="enforce supported claim levels from local evidence artifacts")
    claim_policy_parser.add_argument("--scan-json", type=Path)
    claim_policy_parser.add_argument("--eval-json", type=Path, help="dataset eval JSON used for binary detection claim-strength gating")
    claim_policy_parser.add_argument("--holdout-report", type=Path, help="holdout calibration report used for L3/L4 claim-strength gating")
    claim_policy_parser.add_argument("--source-eval", type=Path)
    claim_policy_parser.add_argument("--model-card", type=Path)
    claim_policy_parser.add_argument("--benchmark", type=Path)
    claim_policy_parser.add_argument("--out", type=Path, required=True)
    claim_policy_parser.add_argument("--md-out", type=Path)
    claim_policy_parser.add_argument("--claim-strength-out", type=Path, help="write only the claim_strength object")
    claim_policy_parser.add_argument("--claim-artifact-dir", type=Path, help="copy claim evidence artifacts and a SHA-256 manifest")

    repro_parser = subparsers.add_parser("repro-package", help="record command, git, environment, and input/artifact checksums")
    repro_parser.add_argument("--command", dest="recorded_command", default="", help="command that produced the recorded artifacts")
    repro_parser.add_argument("--input", action="append", type=Path, default=[], help="input/config/model/manifest file or directory")
    repro_parser.add_argument("--artifact", action="append", type=Path, default=[], help="result artifact file or directory")
    repro_parser.add_argument("--run-id", default="")
    repro_parser.add_argument("--out", type=Path, required=True)
    repro_parser.add_argument("--md-out", type=Path)

    dataset_parser = subparsers.add_parser("dataset", help="discover a labeled dataset and write a manifest")
    dataset_parser.add_argument("folder", type=Path)
    dataset_parser.add_argument("--manifest-out", type=Path, required=True)
    dataset_parser.add_argument("--schema-out", type=Path, help="write the canonical ground-truth schema")
    dataset_parser.add_argument("--fingerprints", action="store_true", help="include SHA-256 fingerprints in the manifest")
    dataset_parser.add_argument("--checksum-out", type=Path, help="write a SHA-256 checksum manifest for all dataset files")
    dataset_parser.add_argument("--audit-out", type=Path, help="write dataset audit JSON")
    dataset_parser.add_argument("--provenance-json-out", type=Path, help="write dataset provenance JSON")
    dataset_parser.add_argument("--provenance-html-out", type=Path, help="write dataset provenance HTML")
    dataset_parser.add_argument("--split-out", type=Path, help="write deterministic train/val/test split plan")
    dataset_parser.add_argument("--split-ratios", default="0.8,0.1,0.1", help="train,val,test split ratios")
    dataset_parser.add_argument("--split-seed", default="deepfake-lens-v1")
    dataset_parser.add_argument("--robustness-out", type=Path, help="write robustness transform plan")
    dataset_parser.add_argument("--no-recursive", action="store_true")

    dataset_import_parser = subparsers.add_parser("dataset-import", help="import CSV/JSON rows into the canonical manifest schema")
    dataset_import_parser.add_argument("input", type=Path)
    dataset_import_parser.add_argument("--out", type=Path, required=True)
    dataset_import_parser.add_argument("--root", type=Path)
    dataset_import_parser.add_argument("--preset", choices=sorted(PUBLIC_DATASET_PRESETS), default="auto", help="public dataset layout preset")

    dataset_validate_parser = subparsers.add_parser("dataset-validate", help="validate benchmark split manifest labels and leakage")
    dataset_validate_parser.add_argument("manifest", type=Path)
    dataset_validate_parser.add_argument("--out", type=Path, required=True)
    dataset_validate_parser.add_argument("--root", type=Path)

    dataset_fetch_parser = subparsers.add_parser("dataset-fetch", help="download a small reproducible public dataset sample")
    dataset_fetch_parser.add_argument(
        "--source",
        choices=[
            "aigc",
            "aigc-detection-benchmark",
            "avgen-video",
            "avgen-bench",
            "asvspoof5-2024",
            "cifake",
            "defactify",
            "dfdc",
            "forgespectrum",
            "genimage",
            "mlaad",
            "project1",
            "wavefake",
            "x-aigd",
        ],
        default="aigc",
        help="public source to fetch or dry-run",
    )
    dataset_fetch_parser.add_argument("--out-root", type=Path, required=True, help="local dataset folder to create")
    dataset_fetch_parser.add_argument("--dry-run", action="store_true", help="emit acquisition plan without downloading or writing media")
    dataset_fetch_parser.add_argument("--dry-run-out", type=Path, help="write dataset fetch dry-run JSON")
    dataset_fetch_parser.add_argument("--rows", type=int, default=100)
    dataset_fetch_parser.add_argument("--offset", type=int, default=0)
    dataset_fetch_parser.add_argument("--split", default="test")
    dataset_fetch_parser.add_argument("--config", default="default")
    dataset_fetch_parser.add_argument("--rows-url", default=HF_ROWS_URL)
    dataset_fetch_parser.add_argument("--zip-url", help="direct zip URL for zip-backed public datasets such as project1")
    dataset_fetch_parser.add_argument("--models", help="comma-separated model folders for avgen-video, e.g. Sora_2,Veo_3.1_fast,Kling_2.6")
    dataset_fetch_parser.add_argument("--categories", default=",".join(DEFAULT_AVGEN_CATEGORIES), help="comma-separated AVGen-Bench categories for avgen-video")
    dataset_fetch_parser.add_argument("--per-model", type=int, default=1, help="maximum videos to download per requested AVGen model")
    dataset_fetch_parser.add_argument("--max-video-bytes", type=int, default=16 * 1024 * 1024, help="skip AVGen videos larger than this many bytes")
    dataset_fetch_parser.add_argument("--api-url", default=HF_DATASET_API_URL, help="Hugging Face dataset API base URL for avgen-video")
    dataset_fetch_parser.add_argument("--timeout-seconds", type=float, default=60.0)
    dataset_fetch_parser.add_argument("--summary-out", type=Path)

    return {
        "datasets": datasets_parser,
        "dataset-sources": datasets_parser,
        "ai-sources": ai_sources_parser,
        "content-provenance": content_provenance_parser,
        "red-team": red_team_parser,
        "hard-examples": hard_examples_parser,
        "hard-regression": hard_regression_parser,
        "claim-policy": claim_policy_parser,
        "repro-package": repro_parser,
        "dataset": dataset_parser,
        "dataset-import": dataset_import_parser,
        "dataset-validate": dataset_validate_parser,
        "dataset-fetch": dataset_fetch_parser,
    }
