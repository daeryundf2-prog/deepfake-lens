from __future__ import annotations

import argparse

from .cli_shared import *


def add_model_parsers(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> dict[str, argparse.ArgumentParser]:
    source_train_parser = subparsers.add_parser("source-train", help="train a local pixel source-attribution baseline from source_label manifest records")
    source_train_parser.add_argument("folder", type=Path)
    source_train_parser.add_argument("--manifest", type=Path, help="use a dataset manifest instead of folder discovery")
    source_train_parser.add_argument("--out", type=Path, required=True)
    source_train_parser.add_argument("--max-side", type=int, default=192)
    source_train_parser.add_argument("--min-class-count", type=int, default=1)
    source_train_parser.add_argument("--split", help="train only records with the given split or comma-separated splits")

    source_eval_parser = subparsers.add_parser("source-eval", help="evaluate a pixel source-attribution model against source_label records")
    source_eval_parser.add_argument("folder", type=Path)
    source_eval_parser.add_argument("--manifest", type=Path, help="use a dataset manifest instead of folder discovery")
    source_eval_parser.add_argument("--holdout-manifest", type=Path, help="evaluate against a separate holdout manifest")
    source_eval_parser.add_argument("--split", help="evaluate only records with the given split or comma-separated splits")
    source_eval_parser.add_argument("--model", type=Path)
    source_eval_parser.add_argument("--out", type=Path)
    source_eval_parser.add_argument("--md-out", type=Path, help="write human-readable Markdown source evaluation summary")

    source_robustness_parser = subparsers.add_parser("source-robustness", help="plan or evaluate source-attribution robustness transforms")
    source_robustness_parser.add_argument("folder", type=Path)
    source_robustness_parser.add_argument("--manifest", type=Path, help="use a dataset manifest instead of folder discovery")
    source_robustness_parser.add_argument("--split", help="use only records with the given split or comma-separated splits")
    source_robustness_parser.add_argument("--model", type=Path, help="source-attribution model for evaluation")
    source_robustness_parser.add_argument("--plan-out", type=Path, help="write transform variant plan JSON")
    source_robustness_parser.add_argument("--out", type=Path, help="write robustness evaluation JSON")

    model_card_parser = subparsers.add_parser("model-card", help="write a model/data card from model and evaluation artifacts")
    model_card_parser.add_argument("--model", type=Path, required=True)
    model_card_parser.add_argument("--source-eval", type=Path)
    model_card_parser.add_argument("--benchmark", type=Path)
    model_card_parser.add_argument("--manifest", type=Path)
    model_card_parser.add_argument("--out", type=Path, required=True)
    model_card_parser.add_argument("--md-out", type=Path)

    models_parser = subparsers.add_parser("models", help="list researched detector integration candidates")
    models_parser.add_argument("--status", action="store_true", help="write the fail-closed model profile governance inventory")
    models_parser.add_argument("--cache-status", action="store_true", help="print local checkpoint cache status")
    models_parser.add_argument("--activate-profile", type=Path, help="activate a runtime profile after checkpoint and license are ready")
    models_parser.add_argument("--activate-stack", type=Path, help="activate a model stack profile by enabling active members")
    models_parser.add_argument("--license-accepted", action="store_true", help="confirm upstream license review for profile activation")
    models_parser.add_argument("--focus", help="filter by task, key, name, or adapter target")
    models_parser.add_argument("--media", choices=["image", "video", "audio", "text", "benchmark"], help="filter candidates by media type")
    models_parser.add_argument("--json-out", type=Path)
    models_parser.add_argument("--out", type=Path, help="alias for --json-out, or --check-out when --check-profile is used")
    models_parser.add_argument("--profile-out", type=Path, help="write a runtime profile for a candidate checkpoint")
    models_parser.add_argument("--audio-profile-out", type=Path, help="write an audio model profile for an audio candidate")
    models_parser.add_argument("--adapter-plan-out", type=Path, help="write a local adapter validation plan for a candidate")
    models_parser.add_argument("--adapter-matrix-out", type=Path, help="write adapter plans for all candidate/research detectors")
    models_parser.add_argument("--validation-suite-out", type=Path, help="write an executable adapter validation command suite")
    models_parser.add_argument("--zero-shot-plan-out", type=Path, help="write external detector zero-shot benchmark plan")
    models_parser.add_argument("--zero-shot-artifact-root", type=Path, default=Path("artifacts/zero-shot"))
    models_parser.add_argument("--validation-root", type=Path, default=Path("data/raw"))
    models_parser.add_argument("--validation-candidates", help="comma-separated candidate keys for the validation suite")
    models_parser.add_argument("--checkpoint-dir", type=Path, help="directory containing candidate checkpoint files")
    models_parser.add_argument("--candidate", default="aide-iclr-2025")
    models_parser.add_argument("--checkpoint", type=Path)
    models_parser.add_argument(
        "--runtime",
        choices=[
            "auto",
            "onnx",
            "torchscript",
            "external-command",
            "fsd",
            "hf-image-classification",
            "huggingface-image-classification",
            "transformers-image-classification",
            "hf-audio-classification",
            "huggingface-audio-classification",
            "transformers-audio-classification",
        ],
    )
    models_parser.add_argument("--input-size", type=int, default=224)
    models_parser.add_argument("--score-index", type=int, default=1)
    models_parser.add_argument("--command-template", help="external-command adapter template")
    models_parser.add_argument("--allow-external-command", action="store_true", help="enable trusted local command execution in the written profile")
    models_parser.add_argument("--timeout-seconds", type=int, default=120)
    models_parser.add_argument("--stack-out", type=Path, help="write a weighted model-stack profile")
    models_parser.add_argument("--stack-model", action="append", default=[], help="model profile path or path:weight; repeat for ensembles")
    models_parser.add_argument("--stack-name", default="Deepfake Lens detector stack")
    models_parser.add_argument("--stack-vote-threshold", type=int, default=50)
    models_parser.add_argument("--profile-pack-dir", type=Path, help="write AIDE/SPAI/FSD/Dual-Path/CLIDE runtime profiles and stack profiles")
    models_parser.add_argument("--audio-profile-pack-dir", type=Path, help="write researched audio detector/watermark profile scaffolds")
    models_parser.add_argument("--runtime-profiles-out", type=Path, help="write local CPU/GPU runtime budget profiles")
    models_parser.add_argument("--check-profile", type=Path, help="validate a profile against one image or a folder containing images")
    models_parser.add_argument("--check-image", type=Path, help="image/folder used with --check-profile")
    models_parser.add_argument("--check-out", type=Path, help="write profile validation JSON")

    neural_parser = subparsers.add_parser("train-neural-plan", help="write a neural training and ONNX export plan")
    neural_parser.add_argument("folder", type=Path)
    neural_parser.add_argument("--out", type=Path, required=True)
    neural_parser.add_argument("--output-dir", type=Path, required=True)
    neural_parser.add_argument("--architecture", default="convnext_tiny")
    neural_parser.add_argument("--image-size", type=int, default=224)
    neural_parser.add_argument("--epochs", type=int, default=10)
    neural_parser.add_argument("--manifest", type=Path, help="use a dataset manifest instead of folder discovery")

    tiles_parser = subparsers.add_parser("tiles", help="run high-resolution pixel tile analysis for one image")
    tiles_parser.add_argument("image", type=Path)
    tiles_parser.add_argument("--out", type=Path, required=True)
    tiles_parser.add_argument("--heatmap-out", type=Path)
    tiles_parser.add_argument("--max-side", type=int, default=512)

    audio_parser = subparsers.add_parser("audio", help="analyze standalone audio files or extracted video audio tracks")
    audio_parser.add_argument("target", type=Path)
    audio_parser.add_argument("--out", type=Path, required=True)
    audio_parser.add_argument("--artifact-root", type=Path)
    audio_parser.add_argument("--extract-video-audio", action="store_true", help="extract video audio tracks with ffmpeg before analysis")
    audio_parser.add_argument("--segment-seconds", type=float, default=4.0)
    audio_parser.add_argument("--overlap-seconds", type=float, default=0.0)
    audio_parser.add_argument("--max-analysis-seconds", type=float, default=120.0)
    audio_parser.add_argument("--sample-rate", type=int, default=16000)
    audio_parser.add_argument("--model-path", type=Path)
    audio_parser.add_argument("--manifest", type=Path, help="attach held-out audio anti-spoof labels and condition metadata")
    audio_parser.add_argument("--threshold", type=int, default=67)

    video_parser = subparsers.add_parser("video", help="plan or run video frame extraction for image scanning")
    video_parser.add_argument("folder", type=Path)
    video_parser.add_argument("--out", type=Path, required=True)
    video_parser.add_argument("--frame-root", type=Path, required=True)
    video_parser.add_argument("--sample-every", type=float, default=2.0)
    video_parser.add_argument("--max-frames-per-video", type=int, default=240)
    video_parser.add_argument("--no-recursive", action="store_true")
    video_parser.add_argument("--extract", action="store_true", help="run ffmpeg commands after writing the plan")
    video_parser.add_argument("--extract-limit", type=int)
    video_parser.add_argument("--extract-timeout-seconds", type=float, default=120.0)
    video_parser.add_argument("--manifest-out", type=Path, help="write a dataset manifest for extracted video frames")
    video_parser.add_argument("--scan-out", type=Path, help="scan extracted frames and write scan JSON")
    video_parser.add_argument("--eval-out", type=Path, help="evaluate extracted frames with the video-frame manifest")
    video_parser.add_argument("--video-report-out", type=Path, help="write video-level aggregation from frame eval results")
    video_parser.add_argument("--face-video-benchmark-out", type=Path, help="write face manipulation/video specialist benchmark JSON")
    video_parser.add_argument("--temporal-out", type=Path, help="write temporal consistency report from frame scan results")
    video_parser.add_argument("--timeline-forensics-out", type=Path, help="write original-container video metadata and timeline forensic JSON")
    video_parser.add_argument("--pixel", choices=sorted(SUPPORTED_PIXEL_MODES), default="deep")
    video_parser.add_argument("--pixel-max-side", type=int, default=DEFAULT_PIXEL_MAX_SIDE)
    video_parser.add_argument("--model-path", type=Path)
    video_parser.add_argument("--threshold", type=int, default=67)
    video_parser.add_argument("--auto-threshold", action="store_true")
    video_parser.add_argument("--target-fpr", type=float, default=0.05)
    video_parser.add_argument("--workers", type=int, default=1)
    video_parser.add_argument("--max-files", type=int, default=DEFAULT_MAX_FILES)

    temporal_parser = subparsers.add_parser("temporal", help="summarize frame-level score consistency from a scan JSON")
    temporal_parser.add_argument("scan_json", type=Path)
    temporal_parser.add_argument("--out", type=Path, required=True)
    temporal_parser.add_argument("--threshold", type=int, default=67)

    perf_parser = subparsers.add_parser("perf", help="measure scan throughput and cache/hash behavior")
    perf_parser.add_argument("folder", type=Path)
    perf_parser.add_argument("--pixel", choices=sorted(SUPPORTED_PIXEL_MODES), default="off")
    perf_parser.add_argument("--pixel-modes", help="comma-separated modes for a performance matrix")
    perf_parser.add_argument("--workers", type=int, default=1)
    perf_parser.add_argument("--worker-counts", help="comma-separated worker counts for a performance matrix")
    perf_parser.add_argument("--runs", type=int, default=1)
    perf_parser.add_argument("--cache", type=Path)
    perf_parser.add_argument("--hash-db", type=Path)
    perf_parser.add_argument("--max-files", type=int, default=DEFAULT_MAX_FILES)
    perf_parser.add_argument("--max-file-bytes", type=int)
    perf_parser.add_argument("--per-file-timeout-seconds", type=float)
    perf_parser.add_argument("--no-recursive", action="store_true")
    perf_parser.add_argument("--out", type=Path, required=True)
    perf_parser.add_argument("--md-out", type=Path)

    return {
        "source-train": source_train_parser,
        "source-eval": source_eval_parser,
        "source-robustness": source_robustness_parser,
        "model-card": model_card_parser,
        "models": models_parser,
        "train-neural-plan": neural_parser,
        "tiles": tiles_parser,
        "audio": audio_parser,
        "video": video_parser,
        "temporal": temporal_parser,
        "perf": perf_parser,
    }
