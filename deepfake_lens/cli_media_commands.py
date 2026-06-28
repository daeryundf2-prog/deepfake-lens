from __future__ import annotations

import argparse
from collections.abc import Mapping

from .cli_shared import *
from .cli_value_parsers import _parse_csv, _parse_int_csv, _perf_summary

def dispatch_media_commands(args: argparse.Namespace, parsers: Mapping[str, argparse.ArgumentParser]) -> int | None:
    audio_parser = parsers["audio"]
    perf_parser = parsers["perf"]
    video_parser = parsers["video"]
    if args.command == "audio":
        if not args.target.exists():
            audio_parser.error("target does not exist")
        if args.segment_seconds <= 0:
            audio_parser.error("--segment-seconds must be positive")
        if args.overlap_seconds < 0:
            audio_parser.error("--overlap-seconds must be non-negative")
        if args.overlap_seconds >= args.segment_seconds:
            audio_parser.error("--overlap-seconds must be smaller than --segment-seconds")
        if args.max_analysis_seconds <= 0:
            audio_parser.error("--max-analysis-seconds must be positive")
        if args.sample_rate < 8000:
            audio_parser.error("--sample-rate must be at least 8000")
        if not 0 <= args.threshold <= 100:
            audio_parser.error("--threshold must be between 0 and 100")
        if args.model_path and not args.model_path.exists():
            audio_parser.error("--model-path does not exist")
        if args.manifest and not args.manifest.exists():
            audio_parser.error("--manifest does not exist")
        payload = build_audio_analysis_report(
            args.target,
            artifact_root=args.artifact_root,
            extract_video_audio_tracks=args.extract_video_audio,
            segment_seconds=args.segment_seconds,
            overlap_seconds=args.overlap_seconds,
            max_analysis_seconds=args.max_analysis_seconds,
            sample_rate=args.sample_rate,
            model_path=args.model_path,
            threshold=args.threshold,
        )
        if args.manifest:
            manifest_root = args.target if args.target.is_dir() else args.target.parent
            payload = enrich_audio_report_with_manifest(payload, args.manifest, root=manifest_root, threshold=args.threshold)
        write_audio_analysis_report(args.out, payload)
        print(json.dumps({"out": str(args.out), **object_value(payload.get("summary"))}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "video":
        if args.sample_every <= 0:
            video_parser.error("--sample-every must be positive")
        if args.max_frames_per_video < 1:
            video_parser.error("--max-frames-per-video must be at least 1")
        if args.extract_timeout_seconds <= 0:
            video_parser.error("--extract-timeout-seconds must be positive")
        payload = write_video_frame_plan(
            args.folder,
            args.out,
            frame_root=args.frame_root,
            recursive=not args.no_recursive,
            sample_every_seconds=args.sample_every,
            max_frames_per_video=args.max_frames_per_video,
        )
        if args.extract:
            payload["extraction"] = extract_video_frames(payload, limit=args.extract_limit, timeout_seconds=args.extract_timeout_seconds)
            args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        manifest_path = args.manifest_out
        if not manifest_path and (args.eval_out or args.video_report_out or args.face_video_benchmark_out):
            manifest_path = args.frame_root / "video-frame-manifest.json"
        manifest_payload = None
        if manifest_path:
            manifest_payload = write_video_frame_manifest(manifest_path, payload)
        frame_analysis_root = video_frame_analysis_root(payload, frame_root=args.frame_root, source_root=args.folder)
        scan_payload = None
        if args.scan_out or args.temporal_out:
            summary, items = scan_directory(
                frame_analysis_root,
                recursive=True,
                max_files=args.max_files,
                pixel_mode=args.pixel,
                pixel_max_side=args.pixel_max_side,
                model_path=args.model_path,
                workers=args.workers,
            )
            scan_payload = scan_to_json(summary, items)
            if args.scan_out:
                args.scan_out.parent.mkdir(parents=True, exist_ok=True)
                args.scan_out.write_text(json.dumps(scan_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            if args.temporal_out:
                write_temporal_consistency_report(args.temporal_out, scan_payload, threshold=args.threshold)
        eval_payload = None
        report_payload = None
        if args.eval_out or args.video_report_out or args.face_video_benchmark_out:
            if not manifest_path:
                video_parser.error("--eval-out, --video-report-out, or --face-video-benchmark-out requires --manifest-out or writable --frame-root")
            eval_payload = evaluate_dataset(
                frame_analysis_root,
                pixel_mode=args.pixel,
                pixel_max_side=args.pixel_max_side,
                model_path=args.model_path,
                manifest_path=manifest_path,
                max_files=args.max_files,
                calibration_target_false_positive_rate=args.target_fpr,
                auto_threshold=args.auto_threshold,
                threshold_override=args.threshold if not args.auto_threshold else None,
                threshold_source_override="video_cli_threshold",
            )
            if args.eval_out:
                args.eval_out.parent.mkdir(parents=True, exist_ok=True)
                args.eval_out.write_text(json.dumps(eval_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            if args.video_report_out:
                report_payload = write_video_detection_report(args.video_report_out, payload, eval_payload)
            if args.face_video_benchmark_out:
                report_payload = report_payload or build_video_detection_report(payload, eval_payload)
                write_face_video_benchmark(
                    args.face_video_benchmark_out,
                    object_value(report_payload.get("face_video_benchmark")),
                )
        if args.timeline_forensics_out:
            write_video_timeline_forensics_report(args.timeline_forensics_out, payload, video_report=report_payload)
        result = {
            "count": payload["count"],
            "ffmpeg_available": payload["ffmpeg_available"],
            "out": str(args.out),
            "manifest_out": str(manifest_path) if manifest_path else "",
            "manifest_records": object_value(manifest_payload.get("summary")).get("total", 0) if manifest_payload else 0,
            "scan_out": str(args.scan_out) if args.scan_out else "",
            "eval_out": str(args.eval_out) if args.eval_out else "",
            "video_report_out": str(args.video_report_out) if args.video_report_out else "",
            "face_video_benchmark_out": str(args.face_video_benchmark_out) if args.face_video_benchmark_out else "",
            "temporal_out": str(args.temporal_out) if args.temporal_out else "",
            "timeline_forensics_out": str(args.timeline_forensics_out) if args.timeline_forensics_out else "",
            "frame_eval_samples": object_value(eval_payload.get("metrics")).get("samples", 0) if eval_payload else 0,
            "frame_scan_analyzed": object_value(scan_payload.get("summary")).get("analyzed", 0) if scan_payload else 0,
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "temporal":
        payload = json.loads(args.scan_json.read_text(encoding="utf-8"))
        report = write_temporal_consistency_report(args.out, payload, threshold=args.threshold)
        print(json.dumps({"out": str(args.out), "groups": len(object_list(report.get("groups"))), "flagged": report["flagged_groups"]}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "perf":
        if args.runs < 1:
            perf_parser.error("--runs must be at least 1")
        if args.workers < 1:
            perf_parser.error("--workers must be at least 1")
        if args.max_files < 1:
            perf_parser.error("--max-files must be at least 1")
        if args.max_file_bytes is not None and args.max_file_bytes < 1:
            perf_parser.error("--max-file-bytes must be at least 1")
        if args.per_file_timeout_seconds is not None and args.per_file_timeout_seconds < 0:
            perf_parser.error("--per-file-timeout-seconds must be non-negative")
        if args.pixel_modes or args.worker_counts or args.runs > 1:
            try:
                worker_counts = _parse_int_csv(args.worker_counts) if args.worker_counts else [args.workers]
            except argparse.ArgumentTypeError as exc:
                perf_parser.error(str(exc))
            payload = run_performance_matrix(
                args.folder,
                recursive=not args.no_recursive,
                pixel_modes=_parse_csv(args.pixel_modes) if args.pixel_modes else [args.pixel],
                workers=worker_counts,
                cache_path=args.cache,
                hash_db_path=args.hash_db,
                max_files=args.max_files,
                max_file_bytes=args.max_file_bytes,
                per_file_timeout_seconds=args.per_file_timeout_seconds,
                runs=args.runs,
            )
            if args.md_out:
                write_performance_markdown(args.md_out, payload)
        else:
            payload = run_performance_check(
                args.folder,
                recursive=not args.no_recursive,
                pixel_mode=args.pixel,
                workers=args.workers,
                cache_path=args.cache,
                hash_db_path=args.hash_db,
                max_files=args.max_files,
                max_file_bytes=args.max_file_bytes,
                per_file_timeout_seconds=args.per_file_timeout_seconds,
            )
        write_performance_check(args.out, payload)
        print(json.dumps(_perf_summary(args.out, payload), ensure_ascii=False, indent=2))
        return 0
    return None
