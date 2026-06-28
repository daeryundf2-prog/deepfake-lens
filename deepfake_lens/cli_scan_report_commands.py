from __future__ import annotations

import argparse
from collections.abc import Mapping

from .cli_shared import *
from .cli_report_artifacts import _scan_json_evidence_report, _write_scan_evidence_package

def dispatch_scan_report_commands(args: argparse.Namespace, parsers: Mapping[str, argparse.ArgumentParser]) -> int | None:
    report_parser = parsers["report"]
    scan_plan_parser = parsers["scan-plan"]
    if args.command == "scan-plan":
        if args.chunk_size < 1:
            scan_plan_parser.error("--chunk-size must be at least 1")
        if args.max_files < 1:
            scan_plan_parser.error("--max-files must be at least 1")
        if args.workers < 1:
            scan_plan_parser.error("--workers must be at least 1")
        if args.max_file_bytes is not None and args.max_file_bytes < 1:
            scan_plan_parser.error("--max-file-bytes must be at least 1")
        if args.per_file_timeout_seconds is not None and args.per_file_timeout_seconds < 0:
            scan_plan_parser.error("--per-file-timeout-seconds must be non-negative")
        if args.audio_max_analysis_seconds is not None and args.audio_max_analysis_seconds <= 0:
            scan_plan_parser.error("--audio-max-analysis-seconds must be positive")
        payload = write_large_scan_plan(
            args.out,
            args.folder,
            chunk_dir=args.chunk_dir,
            recursive=args.recursive,
            chunk_size=args.chunk_size,
            max_files=args.max_files,
            pixel_mode=args.pixel,
            workers=args.workers,
            checkpoint_every=args.checkpoint_every,
            max_file_bytes=args.max_file_bytes,
            per_file_timeout_seconds=args.per_file_timeout_seconds,
            audio_max_analysis_seconds=args.audio_max_analysis_seconds,
            model_path=args.model_path,
            cache_dir=args.cache_dir,
            progress_dir=args.progress_dir,
            result_dir=args.result_dir,
            allow_symlinks=args.allow_symlinks,
        )
        print(json.dumps({"out": str(args.out), "chunks": payload["chunk_count"], "files": payload["total_files"]}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "scan-merge":
        payload = write_merged_scan_report(args.out, args.reports)
        summary = object_value(payload.get("summary"))
        merge = object_value(payload.get("merge"))
        print(json.dumps({"out": str(args.out), "items": summary.get("total", 0), "sources": merge.get("source_report_count", 0)}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "scan-status":
        payload = build_scan_status(progress_path=args.progress_jsonl, cache_path=args.cache, scan_json_path=args.scan_json)
        if args.out:
            write_scan_status(args.out, payload)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if args.command == "report":
        report_target = args.target or args.folder
        redact_paths = bool(args.redact_paths or args.strict_redaction)
        if args.scan_json:
            if not args.scan_json.exists():
                report_parser.error("--scan-json does not exist")
            if args.include_original_media and not report_target:
                report_parser.error("--include-original-media with --scan-json requires target")
            try:
                payload = _scan_json_evidence_report(
                    args.scan_json,
                    args.evidence_dir,
                    source_target=report_target,
                    include_original_media=args.include_original_media,
                    redact_paths=redact_paths,
                    strict_redaction=args.strict_redaction,
                )
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                print(json.dumps({"error": str(exc), "scan_json": str(args.scan_json)}, ensure_ascii=False, indent=2), file=sys.stderr)
                return 2
            write_json_report(args.out, payload)
            if args.md_out:
                write_scan_evidence_markdown(args.md_out, payload, redact_paths=redact_paths, strict_redaction=args.strict_redaction)
            if args.html_out:
                write_scan_evidence_html(args.html_out, payload, redact_paths=redact_paths, strict_redaction=args.strict_redaction)
            if args.evidence_dir:
                _write_scan_evidence_package(args.evidence_dir, args.scan_json, args.out, payload)
            print(json.dumps({"out": str(args.out), "case_id": payload["case_id"], "evidence_dir": str(args.evidence_dir or "")}, ensure_ascii=False, indent=2))
            return 0
        if report_target is None:
            report_parser.error("target is required unless --scan-json is provided")
        if not report_target.exists():
            report_parser.error("target does not exist")
        if args.pixel_max_side < 16:
            report_parser.error("--pixel-max-side must be at least 16")
        if args.video_sample_seconds <= 0:
            report_parser.error("--video-sample-seconds must be positive")
        if args.workers < 1:
            report_parser.error("--workers must be at least 1")
        if args.max_files < 1:
            report_parser.error("--max-files must be at least 1")
        if args.model_path and not args.model_path.exists():
            report_parser.error("--model-path does not exist")
        report_artifact_root = args.evidence_dir or args.artifact_root
        payload = build_case_report(
            report_target,
            artifact_root=report_artifact_root,
            pixel_mode=args.pixel,
            pixel_max_side=args.pixel_max_side,
            model_path=args.model_path,
            video_sample_seconds=args.video_sample_seconds,
            threshold=args.threshold,
            workers=args.workers,
            max_files=args.max_files,
            extract_videos=not args.no_extract_videos,
            redact_paths=redact_paths,
            strict_redaction=args.strict_redaction,
            include_original_media=args.include_original_media,
        )
        write_case_report_json(args.out, payload)
        if args.md_out:
            write_case_report_markdown(args.md_out, payload)
        if args.html_out:
            write_case_report_html(args.html_out, payload)
        payload["output_fingerprints"] = {
            "json": {
                "path": str(args.out),
                "exists": args.out.exists(),
                "sha256": "",
                "note": "JSON self-hash is omitted because the JSON payload embeds output_fingerprints.",
            },
            **({"markdown": build_path_fingerprint(args.md_out)} if args.md_out else {}),
            **({"html": build_path_fingerprint(args.html_out)} if args.html_out else {}),
        }
        write_case_report_json(args.out, payload)
        if args.md_out:
            write_case_report_markdown(args.md_out, payload)
        if args.html_out:
            write_case_report_html(args.html_out, payload)
        print(json.dumps({"out": str(args.out), "case_id": payload["case_id"], "verdict": payload["verdict"]}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "collect":
        payload = write_collection_plan(args.folder, args.out, minimum_per_source=args.minimum_per_source)
        print(json.dumps({"out": str(args.out), "targets": len(object_list(payload.get("targets")))}, ensure_ascii=False, indent=2))
        return 0
    return None
