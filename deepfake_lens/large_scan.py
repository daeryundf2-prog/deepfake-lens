from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from .core import DEFAULT_MAX_FILES
from .operator_workflow import load_path_list_manifest


def load_path_list(path: Path | str) -> list[Path]:
    return load_path_list_manifest(path)


def write_large_scan_plan(
    path: Path | str,
    folder: Path | str,
    *,
    chunk_dir: Path | str,
    recursive: bool = False,
    chunk_size: int = 1000,
    max_files: int = DEFAULT_MAX_FILES,
    pixel_mode: str = "off",
    workers: int = 1,
    checkpoint_every: int = 25,
    max_file_bytes: int | None = None,
    per_file_timeout_seconds: float | None = None,
    audio_max_analysis_seconds: float | None = None,
    model_path: Path | None = None,
    cache_dir: Path | str | None = None,
    progress_dir: Path | str | None = None,
    result_dir: Path | str | None = None,
    allow_symlinks: bool = False,
) -> dict[str, object]:
    payload = build_large_scan_plan(
        folder,
        chunk_dir=chunk_dir,
        recursive=recursive,
        chunk_size=chunk_size,
        max_files=max_files,
        pixel_mode=pixel_mode,
        workers=workers,
        checkpoint_every=checkpoint_every,
        max_file_bytes=max_file_bytes,
        per_file_timeout_seconds=per_file_timeout_seconds,
        audio_max_analysis_seconds=audio_max_analysis_seconds,
        model_path=model_path,
        cache_dir=cache_dir,
        progress_dir=progress_dir,
        result_dir=result_dir,
        allow_symlinks=allow_symlinks,
    )
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def build_large_scan_plan(
    folder: Path | str,
    *,
    chunk_dir: Path | str,
    recursive: bool = False,
    chunk_size: int = 1000,
    max_files: int = DEFAULT_MAX_FILES,
    pixel_mode: str = "off",
    workers: int = 1,
    checkpoint_every: int = 25,
    max_file_bytes: int | None = None,
    per_file_timeout_seconds: float | None = None,
    audio_max_analysis_seconds: float | None = None,
    model_path: Path | None = None,
    cache_dir: Path | str | None = None,
    progress_dir: Path | str | None = None,
    result_dir: Path | str | None = None,
    allow_symlinks: bool = False,
) -> dict[str, object]:
    root = Path(folder)
    chunks_root = Path(chunk_dir)
    caches = Path(cache_dir) if cache_dir else chunks_root / "cache"
    progress = Path(progress_dir) if progress_dir else chunks_root / "progress"
    results = Path(result_dir) if result_dir else chunks_root / "results"
    for directory in [chunks_root, caches, progress, results]:
        directory.mkdir(parents=True, exist_ok=True)

    paths = list(_discover_paths(root, recursive=recursive, allow_symlinks=allow_symlinks, max_files=max_files))
    chunk_size = max(1, int(chunk_size))
    chunks = []
    for index, group in enumerate(_chunks(paths, chunk_size), 1):
        path_list = chunks_root / f"chunk-{index:04d}.paths"
        cache_path = caches / f"chunk-{index:04d}.cache.json"
        progress_path = progress / f"chunk-{index:04d}.progress.jsonl"
        result_path = results / f"chunk-{index:04d}.scan.json"
        path_list.write_text("\n".join(_relative_text(root, item) for item in group) + "\n", encoding="utf-8")
        command = _scan_command(
            root,
            path_list=path_list,
            cache_path=cache_path,
            progress_path=progress_path,
            result_path=result_path,
            recursive=recursive,
            pixel_mode=pixel_mode,
            workers=workers,
            checkpoint_every=checkpoint_every,
            max_file_bytes=max_file_bytes,
            per_file_timeout_seconds=per_file_timeout_seconds,
            audio_max_analysis_seconds=audio_max_analysis_seconds,
            model_path=model_path,
            allow_symlinks=allow_symlinks,
        )
        chunks.append(
            {
                "index": index,
                "count": len(group),
                "path_list": str(path_list),
                "cache_path": str(cache_path),
                "progress_jsonl": str(progress_path),
                "result_json": str(result_path),
                "command": command,
            }
        )

    result_paths = " ".join(str(item["result_json"]) for item in chunks)
    symlink_policy = "follow_explicitly" if allow_symlinks else "skip_unless_explicit"
    return {
        "version": "large-scan-plan-v1",
        "folder": str(root),
        "recursive": recursive,
        "total_files": len(paths),
        "chunk_size": chunk_size,
        "chunk_count": len(chunks),
        "pixel_mode": pixel_mode,
        "workers": workers,
        "checkpoint_every": checkpoint_every,
        "max_file_bytes": max_file_bytes,
        "per_file_timeout_seconds": per_file_timeout_seconds,
        "audio_max_analysis_seconds": audio_max_analysis_seconds,
        "chunks": chunks,
        "merge_command": f"python -m deepfake_lens scan-merge {result_paths} --out {results / 'merged-scan.json'}" if chunks else "",
        "safety_policy": {
            "local_only": True,
            "explicit_downloads_required": True,
            "symlink_policy": symlink_policy,
            "path_scope": "folder plus workspace-scoped report/cache/progress paths",
            "user_media_uploads": False,
        },
        "backpressure": {
            "chunk_size": chunk_size,
            "workers": workers,
            "checkpoint_every": checkpoint_every,
            "bounded_file_discovery": True,
            "max_files": max_files,
        },
        "timeout_accounting": {
            "per_file_timeout_seconds": per_file_timeout_seconds,
            "audio_max_analysis_seconds": audio_max_analysis_seconds,
            "reports_timeout_count": True,
            "reports_skipped_count": True,
            "status_command": "python -m deepfake_lens scan-status",
        },
        "cache_invalidation": {
            "version": "scan-cache-invalidation-v1",
            "keys": [
                "file_sha256",
                "file_size",
                "metadata_bytes",
                "text_bytes",
                "pixel_mode",
                "pixel_max_side",
                "model_profile",
                "timeout_profile",
                "heatmap_profile",
            ],
            "cache_path_per_chunk": True,
        },
    }


def merge_scan_reports(report_paths: list[Path | str]) -> dict[str, object]:
    items_by_path: dict[str, dict[str, object]] = {}
    source_reports = []
    capped = False
    cached = 0
    for report_path in report_paths:
        path = Path(report_path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
        capped = capped or bool(summary.get("capped", False))
        cached += int(summary.get("cached", 0) or 0)
        source_reports.append(str(path))
        for item in payload.get("items", []) if isinstance(payload.get("items"), list) else []:
            if isinstance(item, dict):
                items_by_path[str(item.get("path", ""))] = item
    items = sorted(items_by_path.values(), key=_item_sort_key)
    summary = _summary_from_items(items, capped=capped, cached=cached)
    return {
        "summary": summary,
        "items": items,
        "merge": {
            "version": "scan-merge-v1",
            "source_reports": source_reports,
            "source_report_count": len(source_reports),
            "deduplicated_items": len(items),
        },
    }


def write_merged_scan_report(path: Path | str, report_paths: list[Path | str]) -> dict[str, object]:
    payload = merge_scan_reports(report_paths)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def build_scan_status(
    *,
    progress_path: Path | str | None = None,
    cache_path: Path | str | None = None,
    scan_json_path: Path | str | None = None,
) -> dict[str, object]:
    progress_events = _read_progress(progress_path)
    item_events = [event for event in progress_events if event.get("event") == "item"]
    finish_events = [event for event in progress_events if event.get("event") == "finish"]
    cache_items = _cache_item_count(cache_path)
    scan_summary = _scan_summary(scan_json_path)
    status = "complete" if finish_events or scan_summary else ("running_or_interrupted" if progress_events else "no_status")
    total = _last_total(progress_events) or _int_value(scan_summary.get("total"))
    processed = len(item_events) or _int_value(scan_summary.get("analyzed"))
    return {
        "version": "scan-status-v1",
        "status": status,
        "progress_jsonl": str(progress_path) if progress_path else "",
        "cache_path": str(cache_path) if cache_path else "",
        "scan_json": str(scan_json_path) if scan_json_path else "",
        "events": len(progress_events),
        "processed_items": processed,
        "total_items": total,
        "completion_ratio": round(processed / max(1, total), 6) if total else 0.0,
        "cache_items": cache_items,
        "last_event": progress_events[-1] if progress_events else {},
        "finish_summary": finish_events[-1].get("summary", {}) if finish_events else scan_summary,
    }


def write_scan_status(path: Path | str, payload: dict[str, object]) -> dict[str, object]:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _discover_paths(root: Path, *, recursive: bool, allow_symlinks: bool, max_files: int) -> Iterable[Path]:
    iterator = root.rglob("*") if recursive else root.iterdir()
    count = 0
    for path in iterator:
        if count >= max_files:
            break
        if path.is_symlink() and not allow_symlinks:
            continue
        if path.is_file() and not path.name.endswith((".ivy.json", ".model.json", ".ocr.txt")):
            count += 1
            yield path


def _chunks(paths: list[Path], size: int) -> Iterable[list[Path]]:
    for index in range(0, len(paths), size):
        yield paths[index : index + size]


def _relative_text(root: Path, path: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def _scan_command(
    root: Path,
    *,
    path_list: Path,
    cache_path: Path,
    progress_path: Path,
    result_path: Path,
    recursive: bool,
    pixel_mode: str,
    workers: int,
    checkpoint_every: int,
    max_file_bytes: int | None,
    per_file_timeout_seconds: float | None,
    audio_max_analysis_seconds: float | None,
    model_path: Path | None,
    allow_symlinks: bool,
) -> str:
    parts = [
        "python -m deepfake_lens scan",
        str(root),
        "--path-list",
        str(path_list),
        "--cache",
        str(cache_path),
        "--checkpoint-every",
        str(checkpoint_every),
        "--progress-jsonl",
        str(progress_path),
        "--json-out",
        str(result_path),
        "--format",
        "json",
        "--pixel",
        pixel_mode,
        "--workers",
        str(workers),
    ]
    if recursive:
        parts.append("--recursive")
    if allow_symlinks:
        parts.append("--allow-symlinks")
    if max_file_bytes is not None:
        parts.extend(["--max-file-bytes", str(max_file_bytes)])
    if per_file_timeout_seconds is not None:
        parts.extend(["--per-file-timeout-seconds", str(per_file_timeout_seconds)])
    if audio_max_analysis_seconds is not None:
        parts.extend(["--audio-max-analysis-seconds", str(audio_max_analysis_seconds)])
    if model_path:
        parts.extend(["--model-path", str(model_path)])
    return " ".join(parts)


def _read_progress(path: Path | str | None) -> list[dict[str, object]]:
    if path is None or not Path(path).exists():
        return []
    events = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            events.append(payload)
    return events


def _cache_item_count(path: Path | str | None) -> int:
    if path is None or not Path(path).exists():
        return 0
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0
    items = payload.get("items", {}) if isinstance(payload, dict) else {}
    return len(items) if isinstance(items, dict) else 0


def _scan_summary(path: Path | str | None) -> dict[str, object]:
    if path is None or not Path(path).exists():
        return {}
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    summary = payload.get("summary") if isinstance(payload, dict) else {}
    return dict(summary) if isinstance(summary, dict) else {}


def _last_total(events: list[dict[str, object]]) -> int:
    for event in reversed(events):
        if "total" in event:
            return _int_value(event["total"])
    return 0


def _summary_from_items(items: list[dict[str, object]], *, capped: bool, cached: int) -> dict[str, object]:
    analyzed = [item for item in items if item.get("status") == "analyzed" and _dict_value(item.get("result"))]
    return {
        "total": len(items),
        "analyzed": len(analyzed),
        "high": sum(1 for item in analyzed if _dict_value(item.get("result")).get("band") == "high"),
        "medium": sum(1 for item in analyzed if _dict_value(item.get("result")).get("band") == "medium"),
        "unknown": sum(1 for item in analyzed if _dict_value(item.get("result")).get("band") == "unknown"),
        "low": sum(1 for item in analyzed if _dict_value(item.get("result")).get("band") == "low"),
        "unsupported_or_failed": sum(1 for item in items if item.get("status") not in {"analyzed", "duplicate", "skipped"}),
        "capped": capped,
        "cached": cached,
        "duplicates": sum(1 for item in items if item.get("status") == "duplicate"),
        "skipped": sum(1 for item in items if item.get("status") == "skipped"),
    }


def _item_sort_key(item: dict[str, object]) -> tuple[int, int, str]:
    result = _dict_value(item.get("result"))
    band = str(result.get("band", item.get("status", "")))
    score = _int_value(result.get("score"))
    bucket = {"high": 0, "medium": 1, "unknown": 2, "low": 3, "duplicate": 4, "skipped": 5}.get(band, 6)
    return (bucket, -score, str(item.get("path", "")).lower())


def _dict_value(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _int_value(value: object) -> int:
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return 0
    return 0
