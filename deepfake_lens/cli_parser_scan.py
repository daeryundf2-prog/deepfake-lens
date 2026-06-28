from __future__ import annotations

import argparse

from .cli_shared import *


def add_scan_parsers(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> dict[str, argparse.ArgumentParser]:
    scan_parser = subparsers.add_parser("scan", help="scan a folder")
    scan_parser.add_argument("folder", type=Path, help="folder to scan")
    scan_parser.add_argument("--recursive", action="store_true", help="scan recursively instead of direct children only")
    scan_parser.add_argument("--max-files", type=int, default=DEFAULT_MAX_FILES, help=f"maximum files to inspect (default: {DEFAULT_MAX_FILES})")
    scan_parser.add_argument("--include-low", action="store_true", help="print low-signal and unsupported rows in the table")
    scan_parser.add_argument("--format", choices=["table", "json"], default="table", help="stdout format")
    scan_parser.add_argument("--json", dest="format", action="store_const", const="json", help="alias for --format json")
    scan_parser.add_argument("--json-out", type=Path, help="write full JSON report")
    scan_parser.add_argument("--csv-out", type=Path, help="write compact CSV report")
    scan_parser.add_argument("--text-bytes", type=int, default=64 * 1024, help="maximum text bytes read from each text file")
    scan_parser.add_argument("--metadata-bytes", type=int, default=4 * 1024 * 1024, help="maximum leading bytes read from each image file")
    scan_parser.add_argument("--pixel", choices=sorted(SUPPORTED_PIXEL_MODES), default="off", help="run local pixel-level experts for images")
    scan_parser.add_argument("--pixel-max-side", type=int, default=DEFAULT_PIXEL_MAX_SIDE, help=f"maximum sampled side for pixel analysis (default: {DEFAULT_PIXEL_MAX_SIDE})")
    scan_parser.add_argument("--heatmaps", action="store_true", help="write PNG heatmaps for deep pixel localization")
    scan_parser.add_argument("--heatmap-dir", type=Path, help="directory for heatmaps (default: folder/deepfake_lens_heatmaps)")
    scan_parser.add_argument("--model-path", type=Path, help="optional external model profile or neural checkpoint path")
    scan_parser.add_argument("--calibration", type=Path, help="attach a calibration profile/contract to the scan JSON")
    scan_parser.add_argument("--fusion-profile", type=Path, help="optional score-fusion profile")
    scan_parser.add_argument("--cache", type=Path, help="JSON cache for resumable large-folder scans")
    scan_parser.add_argument("--resume", action="store_true", help="use a default cache inside the scanned folder")
    scan_parser.add_argument("--checkpoint-every", type=int, default=0, help="write scan cache every N newly analyzed files")
    scan_parser.add_argument("--workers", type=int, default=1, help="parallel file workers for large folders")
    scan_parser.add_argument("--dedupe", action="store_true", help="hash files and mark duplicate content")
    scan_parser.add_argument("--hash-db", type=Path, help="persist duplicate hashes across incremental scans")
    scan_parser.add_argument("--max-file-bytes", type=int, help="skip files larger than this size")
    scan_parser.add_argument("--per-file-timeout-seconds", type=float, help="timeout each file analysis; 0 marks files timeout immediately for fail-fast QA")
    scan_parser.add_argument("--audio-max-analysis-seconds", type=float, default=120.0, help="maximum WAV signal duration analyzed per audio file")
    scan_parser.add_argument("--allow-symlinks", action="store_true", help="follow symlinked files")
    scan_parser.add_argument("--progress", action="store_true", help="print coarse progress messages")
    scan_parser.add_argument("--html-out", type=Path, help="write HTML report")
    scan_parser.add_argument("--pdf-out", type=Path, help="write simple PDF report")
    scan_parser.add_argument("--mixed-json-out", type=Path, help="write a type/risk summary for mixed image/text folders")
    scan_parser.add_argument("--progress-jsonl", type=Path, help="append machine-readable scan progress events")
    scan_parser.add_argument("--job-manifest-out", type=Path, help="write a resumable scan job manifest")
    scan_parser.add_argument("--redact-paths", action="store_true", help="redact paths in HTML/PDF reports")
    scan_parser.add_argument("--path-list", type=Path, help="scan only newline-delimited paths relative to the folder")

    scan_plan_parser = subparsers.add_parser("scan-plan", help="split a large folder scan into resumable chunk commands")
    scan_plan_parser.add_argument("folder", type=Path)
    scan_plan_parser.add_argument("--out", type=Path, required=True)
    scan_plan_parser.add_argument("--chunk-dir", type=Path, required=True)
    scan_plan_parser.add_argument("--recursive", action="store_true")
    scan_plan_parser.add_argument("--chunk-size", type=int, default=1000)
    scan_plan_parser.add_argument("--max-files", type=int, default=DEFAULT_MAX_FILES)
    scan_plan_parser.add_argument("--pixel", choices=sorted(SUPPORTED_PIXEL_MODES), default="off")
    scan_plan_parser.add_argument("--workers", type=int, default=1)
    scan_plan_parser.add_argument("--checkpoint-every", type=int, default=25)
    scan_plan_parser.add_argument("--max-file-bytes", type=int)
    scan_plan_parser.add_argument("--per-file-timeout-seconds", type=float)
    scan_plan_parser.add_argument("--audio-max-analysis-seconds", type=float)
    scan_plan_parser.add_argument("--model-path", type=Path)
    scan_plan_parser.add_argument("--cache-dir", type=Path)
    scan_plan_parser.add_argument("--progress-dir", type=Path)
    scan_plan_parser.add_argument("--result-dir", type=Path)
    scan_plan_parser.add_argument("--allow-symlinks", action="store_true")

    scan_merge_parser = subparsers.add_parser("scan-merge", help="merge multiple chunk scan JSON reports")
    scan_merge_parser.add_argument("reports", type=Path, nargs="+")
    scan_merge_parser.add_argument("--out", type=Path, required=True)

    scan_status_parser = subparsers.add_parser("scan-status", help="summarize progress/cache/result state for a large scan")
    scan_status_parser.add_argument("--progress-jsonl", type=Path)
    scan_status_parser.add_argument("--cache", type=Path)
    scan_status_parser.add_argument("--scan-json", type=Path)
    scan_status_parser.add_argument("--out", type=Path)

    report_parser = subparsers.add_parser("report", help="write a single evidence report for an image, video, text file, or folder")
    report_parser.add_argument("target", type=Path, nargs="?")
    report_parser.add_argument("--folder", type=Path, help="folder to report on; compatibility alias for the positional target")
    report_parser.add_argument("--out", type=Path, required=True, help="write machine-readable case report JSON")
    report_parser.add_argument("--md-out", type=Path, help="write human-readable Markdown report")
    report_parser.add_argument("--html-out", type=Path, help="write human-readable HTML report")
    report_parser.add_argument("--scan-json", type=Path, help="package an existing scan JSON instead of scanning a target again")
    report_parser.add_argument("--evidence-dir", type=Path, help="write a shareable evidence package directory")
    report_parser.add_argument("--artifact-root", type=Path, default=Path("artifacts/case-report"))
    report_parser.add_argument("--pixel", choices=sorted(SUPPORTED_PIXEL_MODES), default="deep")
    report_parser.add_argument("--pixel-max-side", type=int, default=DEFAULT_PIXEL_MAX_SIDE)
    report_parser.add_argument("--model-path", type=Path)
    report_parser.add_argument("--video-sample-seconds", type=float, default=2.0)
    report_parser.add_argument("--threshold", type=int, default=67)
    report_parser.add_argument("--workers", type=int, default=1)
    report_parser.add_argument("--max-files", type=int, default=DEFAULT_MAX_FILES)
    report_parser.add_argument("--redact-paths", action="store_true")
    report_parser.add_argument(
        "--strict-redaction",
        action="store_true",
        help="redact parent paths and basenames in report human outputs; JSON records the strict privacy policy",
    )
    report_parser.add_argument("--no-extract-videos", action="store_true", help="skip ffmpeg extraction and use existing frame artifacts")
    report_parser.add_argument("--include-original-media", action="store_true", help="copy original source files into the case artifact root")

    collect_parser = subparsers.add_parser("collect", help="write a dataset collection plan")
    collect_parser.add_argument("folder", type=Path)
    collect_parser.add_argument("--out", type=Path, required=True)
    collect_parser.add_argument("--minimum-per-source", type=int)

    return {
        "scan": scan_parser,
        "scan-plan": scan_plan_parser,
        "scan-merge": scan_merge_parser,
        "scan-status": scan_status_parser,
        "report": report_parser,
        "collect": collect_parser,
    }
