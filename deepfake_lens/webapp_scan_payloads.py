from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs

from .audio import DEFAULT_MAX_ANALYSIS_SECONDS
from .core import scan_directory, scan_to_json, summarize
from .fusion import apply_fusion_to_items, load_fusion_profile
from .large_scan import load_path_list, write_large_scan_plan
from .webapp_params import _bool_param, _folder_param, _int_param, _multi_values, _optional_float_param, _optional_int_param, _optional_path

def _scan_payload(query: str, *, default_folder: Path | None) -> dict[str, object]:
    params = parse_qs(query)
    folder = _folder_param(params, default_folder)
    pixel = params.get("pixel", ["off"])[0]
    recursive = _bool_param(params, "recursive")
    max_files = _int_param(params, "max_files", 500, min_value=1)
    max_file_bytes = _optional_int_param(params, "max_file_bytes", min_value=1)
    per_file_timeout_seconds = _optional_float_param(params, "per_file_timeout_seconds", min_value=0.0)
    audio_max_analysis_seconds = _optional_float_param(params, "audio_max_analysis_seconds", min_value=0.1)
    dedupe = _bool_param(params, "dedupe")
    heatmaps = _bool_param(params, "heatmaps")
    allow_symlinks = _bool_param(params, "allow_symlinks")
    checkpoint_every = _int_param(params, "checkpoint_every", 0, min_value=0)
    workers = _int_param(params, "workers", 1, min_value=1)
    model_path = _optional_path(params.get("model_path", [""])[0])
    save_path = _optional_path(params.get("save_path", [""])[0])
    cache_path = _optional_path(params.get("cache", [""])[0])
    progress_path = _optional_path(params.get("progress_jsonl", [""])[0])
    path_list_path = _optional_path(params.get("path_list", [""])[0])
    hash_db_path = _optional_path(params.get("hash_db", [""])[0])
    heatmap_dir = _optional_path(params.get("heatmap_dir", [""])[0])
    try:
        fusion_profile = load_fusion_profile(_optional_path(params.get("fusion_profile", [""])[0]))
        summary, items = scan_directory(
            folder,
            recursive=recursive,
            max_files=max_files,
            pixel_mode=pixel,
            heatmaps=heatmaps and pixel == "deep",
            heatmap_dir=heatmap_dir,
            max_file_bytes=max_file_bytes,
            per_file_timeout_seconds=per_file_timeout_seconds,
            audio_max_analysis_seconds=audio_max_analysis_seconds or DEFAULT_MAX_ANALYSIS_SECONDS,
            dedupe=dedupe,
            model_path=model_path,
            cache_path=cache_path,
            checkpoint_every=checkpoint_every,
            workers=workers,
            allow_symlinks=allow_symlinks,
            hash_db_path=hash_db_path,
            progress_path=progress_path,
            path_list=load_path_list(path_list_path) if path_list_path else None,
        )
        if fusion_profile:
            items = apply_fusion_to_items(items, fusion_profile)
            summary = summarize(items, capped=summary.capped, cached=summary.cached)
        payload = scan_to_json(summary, items)
        payload["folder"] = str(folder)
        if progress_path:
            payload["progress_jsonl"] = str(progress_path)
        if cache_path:
            payload["cache_path"] = str(cache_path)
        if path_list_path:
            payload["path_list"] = str(path_list_path)
        if save_path:
            save_path.parent.mkdir(parents=True, exist_ok=True)
            save_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            payload["saved_to"] = str(save_path)
        return payload
    except (OSError, ValueError) as exc:
        return {"error": str(exc)}

def _compare_payload(query: str, *, default_folder: Path | None) -> dict[str, object]:
    params = parse_qs(query)
    folder = _folder_param(params, default_folder)
    pixel = params.get("pixel", ["off"])[0]
    recursive = _bool_param(params, "recursive")
    max_files = _int_param(params, "max_files", 100, min_value=1)
    model_paths = [_optional_path(value) for value in _multi_values(params, "model_path")]
    model_paths = [path for path in model_paths if path is not None] or [None]
    comparisons = []
    try:
        for model_path in model_paths:
            summary, items = scan_directory(folder, recursive=recursive, max_files=max_files, pixel_mode=pixel, model_path=model_path)
            comparisons.append(
                {
                    "model_path": str(model_path) if model_path else "local-only",
                    "summary": summary.to_json(),
                    "scores": [
                        {
                            "path": item.path,
                            "score": item.result.score if item.result else None,
                            "risk": item.result.band_label if item.result else item.status,
                            "source": item.result.source_attribution_label if item.result else "",
                            "content_class": item.result.content_class if item.result else "",
                            "model_score": item.result.model_analysis.score if item.result and item.result.model_analysis else None,
                            "source_confidence": item.result.model_analysis.source_confidence if item.result and item.result.model_analysis else None,
                            "source_top_matches": item.result.model_analysis.source_top_matches if item.result and item.result.model_analysis else [],
                            "source_unknown_reason": item.result.model_analysis.source_unknown_reason if item.result and item.result.model_analysis else "",
                            "content_provenance": item.result.content_provenance if item.result else {},
                            "file_integrity": item.result.file_integrity if item.result else {},
                            "timeline_consistency": item.result.timeline_consistency if item.result else {},
                            "software_traces": item.result.software_traces if item.result else {},
                            "video_metadata": item.result.video_metadata if item.result else {},
                            "evidence_panel": item.result.evidence_panel if item.result else {},
                        }
                        for item in items
                    ],
                }
            )
    except (OSError, ValueError) as exc:
        return {"error": str(exc)}
    return {"version": "web-model-compare-v1", "folder": str(folder), "comparisons": comparisons}

def _plan_payload(query: str, *, default_folder: Path | None) -> dict[str, object]:
    params = parse_qs(query)
    folder = _folder_param(params, default_folder)
    chunk_dir = _optional_path(params.get("chunk_dir", [""])[0])
    if chunk_dir is None:
        return {"error": "missing chunk_dir"}
    out_path = _optional_path(params.get("out", [""])[0]) or chunk_dir / "large-scan-plan.json"
    try:
        payload = write_large_scan_plan(
            out_path,
            folder,
            chunk_dir=chunk_dir,
            recursive=_bool_param(params, "recursive"),
            chunk_size=_int_param(params, "chunk_size", 1000, min_value=1),
            max_files=_int_param(params, "max_files", 5000, min_value=1),
            pixel_mode=params.get("pixel", ["off"])[0],
            workers=_int_param(params, "workers", 1, min_value=1),
            checkpoint_every=_int_param(params, "checkpoint_every", 25, min_value=0),
            max_file_bytes=_optional_int_param(params, "max_file_bytes", min_value=1),
            per_file_timeout_seconds=_optional_float_param(params, "per_file_timeout_seconds", min_value=0.0),
            audio_max_analysis_seconds=_optional_float_param(params, "audio_max_analysis_seconds", min_value=0.1),
            model_path=_optional_path(params.get("model_path", [""])[0]),
            cache_dir=_optional_path(params.get("cache_dir", [""])[0]),
            progress_dir=_optional_path(params.get("progress_dir", [""])[0]),
            result_dir=_optional_path(params.get("result_dir", [""])[0]),
            allow_symlinks=_bool_param(params, "allow_symlinks"),
        )
        payload["saved_to"] = str(out_path)
        return payload
    except (OSError, ValueError) as exc:
        return {"error": str(exc)}
