from __future__ import annotations

import argparse
from collections.abc import Mapping

from .cli_shared import *
from .cli_output import _print_table, _write_csv

def run_scan_command(args: argparse.Namespace, parsers: Mapping[str, argparse.ArgumentParser]) -> int:
    scan_parser = parsers["scan"]
    if args.max_files < 1:
        scan_parser.error("--max-files must be at least 1")
    if args.text_bytes < 1:
        scan_parser.error("--text-bytes must be at least 1")
    if args.metadata_bytes < 1:
        scan_parser.error("--metadata-bytes must be at least 1")
    if args.pixel_max_side < 16:
        scan_parser.error("--pixel-max-side must be at least 16")
    if args.workers < 1:
        scan_parser.error("--workers must be at least 1")
    if args.max_file_bytes is not None and args.max_file_bytes < 1:
        scan_parser.error("--max-file-bytes must be at least 1")
    if args.per_file_timeout_seconds is not None and args.per_file_timeout_seconds < 0:
        scan_parser.error("--per-file-timeout-seconds must be non-negative")
    if args.audio_max_analysis_seconds <= 0:
        scan_parser.error("--audio-max-analysis-seconds must be positive")
    if args.checkpoint_every < 0:
        scan_parser.error("--checkpoint-every must be non-negative")
    if args.heatmaps and args.pixel != "deep":
        scan_parser.error("--heatmaps requires --pixel deep")
    if args.model_path and not args.model_path.exists():
        scan_parser.error("--model-path does not exist")
    if args.calibration and not args.calibration.exists():
        scan_parser.error("--calibration does not exist")
    if args.path_list and not args.path_list.exists():
        scan_parser.error("--path-list does not exist")

    try:
        if args.progress:
            print(f"Analyzing {args.folder} with workers={args.workers}, pixel={args.pixel}...", file=sys.stderr)
        cache_path = args.cache or (args.folder / ".deepfake-lens-scan-cache.json" if args.resume else None)
        summary, items = scan_directory(
            args.folder,
            recursive=args.recursive,
            max_files=args.max_files,
            text_bytes=args.text_bytes,
            metadata_bytes=args.metadata_bytes,
            pixel_mode=args.pixel,
            pixel_max_side=args.pixel_max_side,
            heatmaps=args.heatmaps,
            heatmap_dir=args.heatmap_dir,
            model_path=args.model_path,
            cache_path=cache_path,
            checkpoint_every=args.checkpoint_every,
            workers=args.workers,
            max_file_bytes=args.max_file_bytes,
            per_file_timeout_seconds=args.per_file_timeout_seconds,
            audio_max_analysis_seconds=args.audio_max_analysis_seconds,
            allow_symlinks=args.allow_symlinks,
            dedupe=args.dedupe,
            hash_db_path=args.hash_db,
            progress_path=args.progress_jsonl,
            path_list=load_path_list(args.path_list) if args.path_list else None,
        )
        fusion_profile = load_fusion_profile(args.fusion_profile)
        if fusion_profile:
            items = apply_fusion_to_items(items, fusion_profile)
            summary = summarize(items, capped=summary.capped, cached=summary.cached)
    except InvalidManifestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return CLI_EXIT_CODES["invalid_manifest"]
    except ModuleNotFoundError as exc:
        print(f"error: missing_dependency: {exc}", file=sys.stderr)
        return CLI_EXIT_CODES["missing_dependency"]
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return CLI_EXIT_CODES["unsupported_input"]
    except Exception as exc:
        print(f"error: internal_error: {exc}", file=sys.stderr)
        return CLI_EXIT_CODES["internal_error"]
    if args.progress:
        print(f"Done: analyzed={summary.analyzed}, cached={summary.cached}, total={summary.total}", file=sys.stderr)

    scan_payload = scan_to_json(summary, items)
    if args.calibration:
        scan_payload["calibration"] = calibration_file_metadata(args.calibration)
    scan_text = json.dumps(scan_payload, ensure_ascii=False, indent=2)

    if args.json_out:
        args.json_out.write_text(scan_text + "\n", encoding="utf-8")
    if args.csv_out:
        _write_csv(args.csv_out, items)
    if args.html_out:
        write_html_report(args.html_out, summary, items, redact_paths=args.redact_paths)
    if args.pdf_out:
        write_pdf_report(args.pdf_out, summary, items, redact_paths=args.redact_paths)
    if args.mixed_json_out:
        write_mixed_folder_report(args.mixed_json_out, summary, items)
    if args.job_manifest_out:
        manifest = build_scan_job_manifest(
            args.folder,
            cache_path=cache_path,
            progress_path=args.progress_jsonl,
            output_path=args.json_out,
            status="complete",
        )
        manifest["summary"] = summary.to_json()
        write_scan_job_manifest(args.job_manifest_out, manifest)

    if args.format == "json":
        print(scan_text)
    else:
        _print_table(summary, items, include_low=args.include_low)
    return CLI_EXIT_CODES["success"]
