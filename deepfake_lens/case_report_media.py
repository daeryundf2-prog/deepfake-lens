from __future__ import annotations

from pathlib import Path

from .audio import SUPPORTED_AUDIO_EXTENSIONS, build_audio_analysis_report, write_audio_analysis_report
from .core import scan_directory, scan_to_json
from .video import SUPPORTED_VIDEO_EXTENSIONS, build_video_detection_report, build_video_frame_manifest, build_video_frame_plan, extract_video_frames
from .case_report_core_values import _dict_value, _int_value, _list_value, _write_json

def _scan_target(
    target: Path,
    *,
    pixel_mode: str,
    pixel_max_side: int,
    model_path: Path | None,
    heatmap_root: Path,
    workers: int,
    max_files: int,
):
    if target.is_file():
        return scan_directory(
            target.parent,
            path_list=[Path(target.name)],
            pixel_mode=pixel_mode,
            pixel_max_side=pixel_max_side,
            model_path=model_path,
            heatmaps=pixel_mode == "deep",
            heatmap_dir=heatmap_root,
            workers=workers,
            max_files=1,
        )
    return scan_directory(
        target,
        recursive=True,
        pixel_mode=pixel_mode,
        pixel_max_side=pixel_max_side,
        model_path=model_path,
        heatmaps=pixel_mode == "deep",
        heatmap_dir=heatmap_root,
        workers=workers,
        max_files=max_files,
    )

def _video_case_payload(
    target: Path,
    *,
    frame_root: Path,
    plan_path: Path,
    manifest_path: Path,
    scan_path: Path,
    eval_path: Path,
    report_path: Path,
    pixel_mode: str,
    pixel_max_side: int,
    model_path: Path | None,
    sample_every_seconds: float,
    threshold: int,
    workers: int,
    max_files: int,
    extract_videos: bool,
) -> dict[str, object]:
    if target.is_file() and target.suffix.lower() not in SUPPORTED_VIDEO_EXTENSIONS:
        return {}
    plan = build_video_frame_plan(target, output_root=frame_root, recursive=True, sample_every_seconds=sample_every_seconds)
    if not plan.get("items"):
        return {}
    _write_json(plan_path, plan)
    extract_result = extract_video_frames(plan) if extract_videos else {"version": "video-extract-results-v1", "results": [], "skipped": True}
    frame_root.mkdir(parents=True, exist_ok=True)
    manifest = build_video_frame_manifest(plan)
    _write_json(manifest_path, manifest)
    summary, items = scan_directory(
        frame_root,
        recursive=True,
        pixel_mode=pixel_mode,
        pixel_max_side=pixel_max_side,
        model_path=model_path,
        heatmaps=pixel_mode == "deep",
        heatmap_dir=frame_root.parent / "frame-heatmaps",
        workers=workers,
        max_files=max_files,
    )
    scan_payload = scan_to_json(summary, items)
    _write_json(scan_path, scan_payload)
    eval_payload = _frame_eval_payload(frame_root, manifest_path, scan_payload, pixel_mode=pixel_mode, pixel_max_side=pixel_max_side, model_path=model_path, threshold=threshold, max_files=max_files)
    _write_json(eval_path, eval_payload)
    report = build_video_detection_report(plan, eval_payload, threshold=threshold)
    _write_json(report_path, report)
    return {
        "plan": plan,
        "extract": extract_result,
        "manifest": manifest,
        "scan": scan_payload,
        "eval": eval_payload,
        "report": report,
    }

def _audio_case_payload(
    target: Path,
    *,
    artifact_root: Path,
    report_path: Path,
    model_path: Path | None,
    segment_seconds: float,
    threshold: int,
    extract_video_audio_tracks: bool,
) -> dict[str, object]:
    if target.is_file() and target.suffix.lower() not in SUPPORTED_AUDIO_EXTENSIONS and not extract_video_audio_tracks:
        return {}
    if target.is_file() and target.suffix.lower() not in SUPPORTED_AUDIO_EXTENSIONS and target.suffix.lower() not in SUPPORTED_VIDEO_EXTENSIONS:
        return {}
    payload = build_audio_analysis_report(
        target,
        artifact_root=artifact_root,
        extract_video_audio_tracks=extract_video_audio_tracks,
        segment_seconds=max(0.5, segment_seconds),
        model_path=model_path,
        threshold=threshold,
    )
    summary = _dict_value(payload.get("summary"))
    if _int_value(summary.get("count")) == 0 and not _list_value(payload.get("extract_results")):
        return {}
    write_audio_analysis_report(report_path, payload)
    return payload

def _frame_eval_payload(
    frame_root: Path,
    manifest_path: Path,
    scan_payload: dict[str, object],
    *,
    pixel_mode: str,
    pixel_max_side: int,
    model_path: Path | None,
    threshold: int,
    max_files: int,
) -> dict[str, object]:
    try:
        payload = _case_report_evaluate_dataset()(
            frame_root,
            manifest_path=manifest_path,
            pixel_mode=pixel_mode,
            pixel_max_side=pixel_max_side,
            model_path=model_path,
            threshold_override=threshold,
            max_files=max_files,
        )
        if not payload.get("items") and _eval_rows_from_scan(scan_payload):
            payload["items"] = _eval_rows_from_scan(scan_payload)
            payload["threshold"] = threshold
            payload["threshold_source"] = "case_report_scan_rows"
        return payload
    except (OSError, ValueError) as exc:
        return {
            "version": "video-frame-eval-fallback-v1",
            "threshold": threshold,
            "threshold_source": "case_report_fallback",
            "items": _eval_rows_from_scan(scan_payload),
            "metrics": {"samples": 0},
            "error": str(exc),
        }

def _case_report_evaluate_dataset():
    from . import case_report

    return case_report.evaluate_dataset

def _eval_rows_from_scan(scan_payload: dict[str, object]) -> list[dict[str, object]]:
    rows = []
    for item_value in _list_value(scan_payload.get("items")):
        if not isinstance(item_value, dict):
            continue
        item = _dict_value(item_value)
        result = _dict_value(item.get("result"))
        source_guess = _dict_value(result.get("source_guess"))
        pixel_analysis = _dict_value(result.get("pixel_analysis"))
        model_analysis = _dict_value(result.get("model_analysis"))
        rows.append(
            {
                "path": item.get("path", ""),
                "score": result.get("score", 0),
                "source_guess": source_guess.get("label", ""),
                "pixel_score": pixel_analysis.get("score"),
                "external_model_score": model_analysis.get("score"),
            }
        )
    return rows
