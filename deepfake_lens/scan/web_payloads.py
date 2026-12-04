"""Web scan payload handlers. # noqa: SIZE_OK — scoped compatibility module."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from urllib.parse import parse_qs

from ..audio import DEFAULT_MAX_ANALYSIS_SECONDS
from ..core import scan_directory, scan_to_json, summarize
from ..core_paths import PathListBoundaryError
from ..core_worker import ScanCancelledError
from ..fusion import apply_fusion_to_items, load_fusion_profile
from ..json_types import JsonObject
from ..large_scan import load_path_list, write_large_scan_plan
from ..operator_workflow import InvalidManifestError
from ..web.errors import WebPayload, web_error
from ..webapp_params import (
    MAX_WEB_AUDIO_ANALYSIS_SECONDS,
    MAX_WEB_CHECKPOINT_EVERY,
    MAX_WEB_CHUNK_SIZE,
    MAX_WEB_COMPARE_FILES,
    MAX_WEB_COMPARE_MODELS,
    MAX_WEB_FILE_BYTES,
    MAX_WEB_PER_FILE_TIMEOUT_SECONDS,
    MAX_WEB_SCAN_FILES,
    MAX_WEB_WORKERS,
    ResourceParameterError,
    _bool_param,
    _folder_param,
    _int_param,
    _multi_values,
    _optional_float_param,
    _optional_int_param,
    _optional_path,
)


def _validate_scan_resource_params(query: str) -> None:
    params = parse_qs(query, keep_blank_values=True)
    _ = _int_param(params, "max_files", 500, min_value=1, max_value=MAX_WEB_SCAN_FILES)
    _ = _optional_int_param(params, "max_file_bytes", min_value=1, max_value=MAX_WEB_FILE_BYTES)
    _ = _optional_float_param(
        params,
        "per_file_timeout_seconds",
        min_value=0.0,
        max_value=MAX_WEB_PER_FILE_TIMEOUT_SECONDS,
    )
    _ = _optional_float_param(
        params,
        "audio_max_analysis_seconds",
        min_value=0.1,
        max_value=MAX_WEB_AUDIO_ANALYSIS_SECONDS,
    )
    _ = _int_param(params, "checkpoint_every", 0, min_value=0, max_value=MAX_WEB_CHECKPOINT_EVERY)
    _ = _int_param(params, "workers", 1, min_value=1, max_value=MAX_WEB_WORKERS)

def _scan_payload(
    query: str,
    *,
    default_folder: Path | None,
    cancel_event: threading.Event | None = None,
) -> WebPayload:
    _raise_if_cancelled(cancel_event)
    _validate_scan_resource_params(query)
    params = parse_qs(query, keep_blank_values=True)
    folder = _folder_param(params, default_folder)
    pixel = params.get("pixel", ["off"])[0]
    recursive = _bool_param(params, "recursive")
    max_files = _int_param(params, "max_files", 500, min_value=1, max_value=MAX_WEB_SCAN_FILES)
    max_file_bytes = _optional_int_param(params, "max_file_bytes", min_value=1, max_value=MAX_WEB_FILE_BYTES)
    per_file_timeout_seconds = _optional_float_param(
        params,
        "per_file_timeout_seconds",
        min_value=0.0,
        max_value=MAX_WEB_PER_FILE_TIMEOUT_SECONDS,
    )
    audio_max_analysis_seconds = _optional_float_param(
        params,
        "audio_max_analysis_seconds",
        min_value=0.1,
        max_value=MAX_WEB_AUDIO_ANALYSIS_SECONDS,
    )
    dedupe = _bool_param(params, "dedupe")
    heatmaps = _bool_param(params, "heatmaps")
    allow_symlinks = _bool_param(params, "allow_symlinks")
    checkpoint_every = _int_param(params, "checkpoint_every", 0, min_value=0, max_value=MAX_WEB_CHECKPOINT_EVERY)
    workers = _int_param(params, "workers", 1, min_value=1, max_value=MAX_WEB_WORKERS)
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
            cancel_event=cancel_event,
        )
        _raise_if_cancelled(cancel_event)
        if fusion_profile:
            items = apply_fusion_to_items(items, fusion_profile)
            summary = summarize(items, capped=summary.capped, cached=summary.cached)
        _raise_if_cancelled(cancel_event)
        payload = scan_to_json(summary, items)
        payload["folder"] = str(folder)
        if progress_path:
            payload["progress_jsonl"] = str(progress_path)
        if cache_path:
            payload["cache_path"] = str(cache_path)
        if path_list_path:
            payload["path_list"] = str(path_list_path)
        _raise_if_cancelled(cancel_event)
        if save_path:
            save_path.parent.mkdir(parents=True, exist_ok=True)
            _ = save_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            payload["saved_to"] = str(save_path)
        return payload
    except PathListBoundaryError:
        return web_error(
            "path_not_allowed",
            "Path-list entries must stay inside the selected local scan root.",
            {"field": "path_list", "reason": "entry_outside_scan_root"},
        )
    except InvalidManifestError:
        return web_error(
            "invalid_path_list",
            "Path-list manifest entries must be valid local path rows.",
            {"field": "path_list", "reason": "malformed_entry"},
        )
    except (OSError, ValueError):
        return web_error("unsupported_path", "Scan input could not be opened as a supported local path.", {"field": "folder"})


def _raise_if_cancelled(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise ScanCancelledError

def _compare_payload(
    query: str,
    *,
    default_folder: Path | None,
    cancel_event: threading.Event | None = None,
) -> WebPayload:
    _raise_if_cancelled(cancel_event)
    params = parse_qs(query, keep_blank_values=True)
    folder = _folder_param(params, default_folder)
    pixel = params.get("pixel", ["off"])[0]
    recursive = _bool_param(params, "recursive")
    max_files = _int_param(params, "max_files", 100, min_value=1, max_value=MAX_WEB_COMPARE_FILES)
    max_file_bytes = _optional_int_param(
        params,
        "max_file_bytes",
        min_value=1,
        max_value=MAX_WEB_FILE_BYTES,
    )
    per_file_timeout_seconds = _optional_float_param(
        params,
        "per_file_timeout_seconds",
        min_value=0.0,
        max_value=MAX_WEB_PER_FILE_TIMEOUT_SECONDS,
    )
    audio_max_analysis_seconds = _optional_float_param(
        params,
        "audio_max_analysis_seconds",
        min_value=0.1,
        max_value=MAX_WEB_AUDIO_ANALYSIS_SECONDS,
    )
    workers = _int_param(params, "workers", 1, min_value=1, max_value=MAX_WEB_WORKERS)
    model_values = _multi_values(params, "model_path")
    if len(model_values) > MAX_WEB_COMPARE_MODELS:
        raise ResourceParameterError(
            "model_path",
            str(len(model_values)),
            "out_of_range",
            1,
            MAX_WEB_COMPARE_MODELS,
        )
    model_paths = [_optional_path(value) for value in model_values]
    model_paths = [path for path in model_paths if path is not None] or [None]
    comparisons: list[JsonObject] = []
    try:
        for model_path in model_paths:
            _raise_if_cancelled(cancel_event)
            summary, items = scan_directory(
                folder,
                recursive=recursive,
                max_files=max_files,
                pixel_mode=pixel,
                model_path=model_path,
                max_file_bytes=max_file_bytes,
                per_file_timeout_seconds=per_file_timeout_seconds,
                audio_max_analysis_seconds=audio_max_analysis_seconds or DEFAULT_MAX_ANALYSIS_SECONDS,
                workers=workers,
                cancel_event=cancel_event,
            )
            _raise_if_cancelled(cancel_event)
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
    except (OSError, ValueError):
        return web_error("scan_compare_failed", "Model comparison could not read the requested local inputs.")
    return {"version": "web-model-compare-v1", "folder": str(folder), "comparisons": comparisons}

def _plan_payload(query: str, *, default_folder: Path | None) -> WebPayload:
    params = parse_qs(query)
    folder = _folder_param(params, default_folder)
    chunk_dir = _optional_path(params.get("chunk_dir", [""])[0])
    if chunk_dir is None:
        return web_error(
            "missing_chunk_dir",
            "Large-scan planning requires a local chunk directory.",
            {"field": "chunk_dir"},
        )
    out_path = _optional_path(params.get("out", [""])[0]) or chunk_dir / "large-scan-plan.json"
    chunk_size = _int_param(params, "chunk_size", 1000, min_value=1, max_value=MAX_WEB_CHUNK_SIZE)
    max_files = _int_param(params, "max_files", 5000, min_value=1, max_value=MAX_WEB_SCAN_FILES)
    workers = _int_param(params, "workers", 1, min_value=1, max_value=MAX_WEB_WORKERS)
    checkpoint_every = _int_param(
        params,
        "checkpoint_every",
        25,
        min_value=0,
        max_value=MAX_WEB_CHECKPOINT_EVERY,
    )
    max_file_bytes = _optional_int_param(
        params,
        "max_file_bytes",
        min_value=1,
        max_value=MAX_WEB_FILE_BYTES,
    )
    per_file_timeout_seconds = _optional_float_param(
        params,
        "per_file_timeout_seconds",
        min_value=0.0,
        max_value=MAX_WEB_PER_FILE_TIMEOUT_SECONDS,
    )
    audio_max_analysis_seconds = _optional_float_param(
        params,
        "audio_max_analysis_seconds",
        min_value=0.1,
        max_value=MAX_WEB_AUDIO_ANALYSIS_SECONDS,
    )
    try:
        payload = write_large_scan_plan(
            out_path,
            folder,
            chunk_dir=chunk_dir,
            recursive=_bool_param(params, "recursive"),
            chunk_size=chunk_size,
            max_files=max_files,
            pixel_mode=params.get("pixel", ["off"])[0],
            workers=workers,
            checkpoint_every=checkpoint_every,
            max_file_bytes=max_file_bytes,
            per_file_timeout_seconds=per_file_timeout_seconds,
            audio_max_analysis_seconds=audio_max_analysis_seconds,
            model_path=_optional_path(params.get("model_path", [""])[0]),
            cache_dir=_optional_path(params.get("cache_dir", [""])[0]),
            progress_dir=_optional_path(params.get("progress_dir", [""])[0]),
            result_dir=_optional_path(params.get("result_dir", [""])[0]),
            allow_symlinks=_bool_param(params, "allow_symlinks"),
        )
        payload["saved_to"] = str(out_path)
        return payload
    except (OSError, ValueError):
        return web_error("scan_plan_failed", "Large-scan plan could not be created for the requested local inputs.")
