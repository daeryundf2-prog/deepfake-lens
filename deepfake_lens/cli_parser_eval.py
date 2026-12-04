from __future__ import annotations

import argparse

from .cli_shared import *


def add_eval_parsers(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> dict[str, argparse.ArgumentParser]:
    eval_parser = subparsers.add_parser("eval", help="evaluate a labeled dataset")
    eval_parser.add_argument("folder", type=Path)
    eval_parser.add_argument("--pixel", choices=sorted(SUPPORTED_PIXEL_MODES), default="deep")
    eval_parser.add_argument("--pixel-max-side", type=int, default=DEFAULT_PIXEL_MAX_SIDE)
    eval_parser.add_argument("--calibration", type=Path)
    eval_parser.add_argument("--auto-threshold", action="store_true", help="apply the recommended threshold from this labeled eval run")
    eval_parser.add_argument("--target-fpr", type=float, default=0.05, help="target false-positive rate for auto threshold and recommended calibration")
    eval_parser.add_argument("--calibration-out", type=Path, help="write the recommended threshold profile from this eval run")
    eval_parser.add_argument("--model-path", type=Path)
    eval_parser.add_argument("--manifest", type=Path, help="use a dataset manifest instead of folder discovery")
    eval_parser.add_argument("--split", help="evaluate only records with the given split or comma-separated splits")
    eval_parser.add_argument("--fusion-profile", type=Path)
    eval_parser.add_argument("--max-files", type=int)
    eval_parser.add_argument("--json-out", type=Path)
    eval_parser.add_argument("--claim-artifact-dir", type=Path, help="write eval JSON and SHA-256 manifest under this directory")
    eval_parser.add_argument("--html-out", type=Path)
    eval_parser.add_argument("--case-html-out", type=Path)
    eval_parser.add_argument("--case-review-jsonl-out", type=Path)
    eval_parser.add_argument("--overlay-html-out", type=Path, help="write heatmap/tile overlay review HTML")
    eval_parser.add_argument("--localization-benchmark-out", type=Path, help="write IoU/Dice localization benchmark JSON")
    eval_parser.add_argument("--patch-manifest-out", type=Path, help="write top localization tiles as a patch manifest")
    eval_parser.add_argument("--patch-html-out", type=Path, help="write a patch manifest HTML review table")
    eval_parser.add_argument("--patch-min-score", type=int, default=48, help="minimum normalized tile score for patch manifest rows")
    eval_parser.add_argument("--patch-top-k", type=int, default=4, help="maximum patch rows per image")
    eval_parser.add_argument("--false-positive-out", type=Path)
    eval_parser.add_argument("--false-negative-out", type=Path)
    eval_parser.add_argument("--localization", action="store_true", help="write heatmaps and score them against mask files when present")
    eval_parser.add_argument("--heatmap-dir", type=Path)
    eval_parser.add_argument("--robustness", action="store_true", help="also summarize transform-named robustness folders")
    eval_parser.add_argument("--eval-gate", "--level4-gate", "--l4-gate", dest="l4_gate", action="store_true", help="also evaluate claim gate metrics (AUROC, AP, FPR, FNR, ECE)")
    eval_parser.add_argument("--eval-gate-out", "--level4-gate-out", "--l4-gate-out", dest="l4_gate_out", type=Path, help="write claim gate evaluation JSON")
    eval_parser.add_argument("--redact-paths", action="store_true")

    public_smoke_parser = subparsers.add_parser("public-smoke-report", help="summarize public AIGC eval misses by generator")
    public_smoke_parser.add_argument("--eval", type=Path, required=True)
    public_smoke_parser.add_argument("--out", type=Path, required=True)
    public_smoke_parser.add_argument("--md-out", type=Path)
    public_smoke_parser.add_argument("--threshold", type=int, help="override recommended threshold for the generator smoke summary")

    public_benchmark_farm_parser = subparsers.add_parser("public-benchmark-farm", help="write repeatable public benchmark farm evidence")
    public_benchmark_farm_parser.add_argument("--evidence-root", type=Path)
    public_benchmark_farm_parser.add_argument("--local-data-root", type=Path)
    public_benchmark_farm_parser.add_argument("--out", type=Path, required=True)
    public_benchmark_farm_parser.add_argument("--failures-md-out", "--md-out", dest="failures_md_out", type=Path, required=True)
    public_benchmark_farm_parser.add_argument("--max-attempts", type=int, default=100)

    failure_loop_parser = subparsers.add_parser("failure-loop", help="summarize failed eval cases and write retest/fix commands")
    failure_loop_parser.add_argument("eval_paths", nargs="*", type=Path, help="eval or benchmark JSON artifact; repeat for multiple datasets")
    failure_loop_parser.add_argument("--eval", action="append", type=Path, default=[], help="eval JSON artifact; repeat for multiple datasets")
    failure_loop_parser.add_argument("--scan", action="append", type=Path, default=[], help="optional scan/provenance artifact")
    failure_loop_parser.add_argument("--artifact-root", type=Path, default=Path("artifacts/failure-loop"))
    failure_loop_parser.add_argument("--max-cases", type=int, default=80)
    failure_loop_parser.add_argument("--out", type=Path, required=True)
    failure_loop_parser.add_argument("--md-out", type=Path)
    failure_loop_parser.add_argument("--hard-example-manifest-out", type=Path)
    failure_loop_parser.add_argument("--strict-hard-examples", action="store_true", help="return non-zero when hard-example export is blocked")

    model_improve_parser = subparsers.add_parser("model-improve", help="write a detector-model improvement plan from smoke/eval artifacts")
    model_improve_parser.add_argument("--public-smoke", type=Path, help="public-smoke-report JSON from a previous eval")
    model_improve_parser.add_argument("--eval", type=Path, help="eval JSON; used directly or to derive a smoke report")
    model_improve_parser.add_argument("--source-eval", type=Path, help="source-eval JSON for generator attribution gaps")
    model_improve_parser.add_argument("--benchmark", type=Path, help="benchmark JSON for current best-row context")
    model_improve_parser.add_argument("--artifact-root", type=Path, default=Path("artifacts/model-improvement"))
    model_improve_parser.add_argument("--out", type=Path, required=True)
    model_improve_parser.add_argument("--md-out", type=Path)

    patch_parser = subparsers.add_parser("localization-patches", help="extract a patch manifest from an eval JSON report")
    patch_parser.add_argument("eval_json", type=Path)
    patch_parser.add_argument("--out", type=Path, required=True)
    patch_parser.add_argument("--html-out", type=Path)
    patch_parser.add_argument("--min-tile-score", type=int, default=48)
    patch_parser.add_argument("--top-k-per-image", type=int, default=4)
    patch_parser.add_argument("--redact-paths", action="store_true")

    review_parser = subparsers.add_parser("review", help="turn human case-review JSONL into feedback artifacts")
    review_parser.add_argument("review_jsonl", type=Path)
    review_parser.add_argument("--root", type=Path)
    review_parser.add_argument("--out", type=Path, required=True)
    review_parser.add_argument("--manifest-out", type=Path)
    review_parser.add_argument("--csv-out", type=Path)
    review_parser.add_argument("--html-out", type=Path)
    review_parser.add_argument("--split", default="review")
    review_parser.add_argument("--redact-paths", action="store_true")

    benchmark_parser = subparsers.add_parser("benchmark", help="run a matrix benchmark across pixel modes and model profiles")
    benchmark_parser.add_argument("folder", type=Path)
    benchmark_parser.add_argument("--pixel-modes", default="off,deep", help="comma-separated pixel modes")
    benchmark_parser.add_argument("--model-path", type=Path, action="append", default=[])
    benchmark_parser.add_argument("--calibration", type=Path)
    benchmark_parser.add_argument("--manifest", type=Path, help="use a dataset manifest instead of folder discovery")
    benchmark_parser.add_argument("--validate-manifest", action="store_true", help="refuse unlabeled, path-labeled, or split-leaking manifests before benchmarking")
    benchmark_parser.add_argument("--manifest-validation-out", type=Path, help="write manifest validation JSON before benchmarking")
    benchmark_parser.add_argument("--split", help="benchmark only records with the given split or comma-separated splits")
    benchmark_parser.add_argument("--fusion-profile", type=Path)
    benchmark_parser.add_argument("--auto-threshold", action="store_true", help="apply each row's recommended threshold before ranking")
    benchmark_parser.add_argument("--target-fpr", type=float, default=0.05)
    benchmark_parser.add_argument("--robustness", action="store_true")
    benchmark_parser.add_argument("--localization", action="store_true")
    benchmark_parser.add_argument("--max-files", type=int)
    benchmark_parser.add_argument("--json-out", type=Path, required=True)
    benchmark_parser.add_argument("--md-out", type=Path)
    benchmark_parser.add_argument("--html-out", type=Path)

    benchmark_suite_parser = subparsers.add_parser("benchmark-suite", help="run the benchmark matrix across multiple dataset roots")
    benchmark_suite_parser.add_argument("folders", type=Path, nargs="+")
    benchmark_suite_parser.add_argument("--pixel-modes", default="off,deep")
    benchmark_suite_parser.add_argument("--model-path", type=Path, action="append", default=[])
    benchmark_suite_parser.add_argument("--fusion-profile", type=Path)
    benchmark_suite_parser.add_argument("--robustness", action="store_true")
    benchmark_suite_parser.add_argument("--localization", action="store_true")
    benchmark_suite_parser.add_argument("--max-files", type=int)
    benchmark_suite_parser.add_argument("--out", type=Path, required=True)

    eval_farm_parser = subparsers.add_parser("eval-farm", help="run a manifest-backed local evaluation farm")
    eval_farm_parser.add_argument("--config", type=Path, required=True)
    eval_farm_parser.add_argument("--json-out", type=Path, required=True)
    eval_farm_parser.add_argument("--md-out", type=Path)
    eval_farm_parser.add_argument("--cache-out", type=Path)
    eval_farm_parser.add_argument("--previous", type=Path)
    eval_farm_parser.add_argument("--tolerance", type=float, default=0.02)

    fusion_parser = subparsers.add_parser("fusion", help="calibrate a metadata/pixel/model/source fusion profile")
    fusion_parser.add_argument("folder", type=Path)
    fusion_parser.add_argument("--pixel", choices=sorted(SUPPORTED_PIXEL_MODES), default="deep")
    fusion_parser.add_argument("--model-path", type=Path)
    fusion_parser.add_argument("--manifest", type=Path, help="use a dataset manifest instead of folder discovery")
    fusion_parser.add_argument("--target-fpr", type=float, default=0.05)
    fusion_parser.add_argument("--optimize-weights", action="store_true", help="search a small local weight grid before threshold calibration")
    fusion_parser.add_argument("--max-files", type=int)
    fusion_parser.add_argument("--out", type=Path, required=True)

    calibrate_parser = subparsers.add_parser("calibrate", help="fit a score threshold from a labeled dataset")
    calibrate_parser.add_argument("folder", type=Path)
    calibrate_parser.add_argument("--pixel", choices=sorted(SUPPORTED_PIXEL_MODES), default="deep")
    calibrate_parser.add_argument("--pixel-max-side", type=int, default=DEFAULT_PIXEL_MAX_SIDE)
    calibrate_parser.add_argument("--target-fpr", type=float, default=0.05)
    calibrate_parser.add_argument("--max-files", type=int)
    calibrate_parser.add_argument("--model-path", type=Path)
    calibrate_parser.add_argument("--manifest", type=Path, help="use a dataset manifest instead of folder discovery")
    calibrate_parser.add_argument("--split", help="fit threshold only on records with this split or comma-separated splits")
    calibrate_parser.add_argument("--eval-split", help="after fitting, evaluate the threshold on this held-out split")
    calibrate_parser.add_argument("--eval-out", type=Path, help="write held-out evaluation JSON when --eval-split is used")
    calibrate_parser.add_argument("--holdout-report-out", type=Path, help="write a calibration/test split report when --eval-split is used")
    calibrate_parser.add_argument("--report-out", type=Path, help="write a full calibration/evaluation report")
    calibrate_parser.add_argument("--claim-artifact-dir", type=Path, help="write calibration/eval/holdout artifacts and SHA-256 manifest under this directory")
    calibrate_parser.add_argument("--out", type=Path, required=True)

    train_parser = subparsers.add_parser("train", help="train a portable threshold baseline from a labeled dataset")
    train_parser.add_argument("folder", type=Path)
    train_parser.add_argument("--pixel", choices=sorted(SUPPORTED_PIXEL_MODES), default="deep")
    train_parser.add_argument("--pixel-max-side", type=int, default=DEFAULT_PIXEL_MAX_SIDE)
    train_parser.add_argument("--target-fpr", type=float, default=0.05)
    train_parser.add_argument("--max-files", type=int)
    train_parser.add_argument("--manifest", type=Path, help="use a dataset manifest instead of folder discovery")
    train_parser.add_argument("--split", help="train only records with the given split or comma-separated splits")
    train_parser.add_argument("--out", type=Path, required=True)

    train_detector_parser = subparsers.add_parser("train-detector", help="train a dependency-light local pixel detector profile")
    train_detector_parser.add_argument("folder", type=Path)
    train_detector_parser.add_argument("--manifest", type=Path, help="use a dataset manifest instead of folder discovery")
    train_detector_parser.add_argument("--split", default="train", help="train only records with the given split or comma-separated splits")
    train_detector_parser.add_argument("--max-side", type=int, default=192)
    train_detector_parser.add_argument("--min-class-count", type=int, default=1)
    train_detector_parser.add_argument("--target-fpr", type=float, default=0.05)
    train_detector_parser.add_argument("--out", type=Path, required=True)
    train_detector_parser.add_argument("--eval-split", help="evaluate the trained profile on a held-out split")
    train_detector_parser.add_argument("--eval-pixel", choices=sorted(SUPPORTED_PIXEL_MODES), default="off")
    train_detector_parser.add_argument("--eval-out", type=Path)

    return {
        "eval": eval_parser,
        "public-smoke-report": public_smoke_parser,
        "public-benchmark-farm": public_benchmark_farm_parser,
        "failure-loop": failure_loop_parser,
        "model-improve": model_improve_parser,
        "localization-patches": patch_parser,
        "review": review_parser,
        "benchmark": benchmark_parser,
        "benchmark-suite": benchmark_suite_parser,
        "eval-farm": eval_farm_parser,
        "fusion": fusion_parser,
        "calibrate": calibrate_parser,
        "train": train_parser,
        "train-detector": train_detector_parser,
    }
