from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Final

from .audio import DEFAULT_MAX_ANALYSIS_SECONDS
from .core_cache import _cache_hit_item, _cache_key, _duplicate_map, _load_scan_cache, _write_scan_cache
from .core_models import DEFAULT_MAX_FILES, DEFAULT_METADATA_BYTES, DEFAULT_TEXT_BYTES, BatchScanSummary, RiskBand, ScanItem
from .core_paths import _display_path, _selected_paths
from .core_worker import ScanCancelledError, _analyze_file_with_timeout, _timeout_scan_item
from .jobs import append_progress
from .pixel import DEFAULT_PIXEL_MAX_SIDE

SCAN_REPORT_VERSION: Final = "deepfake-lens-scan-report-v1"


def scan_directory(
    directory: Path | str,
    *,
    recursive: bool = False,
    max_files: int = DEFAULT_MAX_FILES,
    text_bytes: int = DEFAULT_TEXT_BYTES,
    metadata_bytes: int = DEFAULT_METADATA_BYTES,
    pixel_mode: str = "off",
    pixel_max_side: int = DEFAULT_PIXEL_MAX_SIDE,
    heatmaps: bool = False,
    heatmap_dir: Path | None = None,
    model_path: Path | None = None,
    cache_path: Path | None = None,
    checkpoint_every: int = 0,
    workers: int = 1,
    max_file_bytes: int | None = None,
    per_file_timeout_seconds: float | None = None,
    audio_max_analysis_seconds: float = DEFAULT_MAX_ANALYSIS_SECONDS,
    allow_symlinks: bool = False,
    dedupe: bool = False,
    hash_db_path: Path | None = None,
    progress_path: Path | None = None,
    path_list: list[Path] | None = None,
    cancel_event: threading.Event | None = None,
) -> tuple[BatchScanSummary, list[ScanItem]]:
    _raise_if_cancelled(cancel_event)
    root = Path(directory)
    if not root.is_dir():
        raise NotADirectoryError(str(root))

    paths, capped = _selected_paths(root, recursive=recursive, max_files=max_files, allow_symlinks=allow_symlinks, path_list=path_list)
    _raise_if_cancelled(cancel_event)
    append_progress(progress_path, "start", root=str(root), total=len(paths), capped=capped, pixel_mode=pixel_mode, workers=workers)

    _raise_if_cancelled(cancel_event)
    duplicates = _duplicate_map(paths, root=root, max_file_bytes=max_file_bytes, hash_db_path=hash_db_path) if dedupe or hash_db_path else {}
    _raise_if_cancelled(cancel_event)
    cache = _load_scan_cache(cache_path)
    cache_items: dict[str, object] = {}
    if cache is not None:
        raw_cache_items = cache.setdefault("items", {})
        if isinstance(raw_cache_items, dict):
            cache_items = {str(key): value for key, value in raw_cache_items.items()}
        cache["items"] = cache_items
    initial_cache_keys = set(cache_items)

    def analyze_one(path: Path) -> tuple[ScanItem, str | None, bool]:
        _raise_if_cancelled(cancel_event)
        if path in duplicates:
            display_path = _display_path(path, root=root)
            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            return ScanItem(display_path, path.name, "duplicate", "duplicate", size, error="duplicate content", duplicate_of=duplicates[path]), None, False
        if max_file_bytes is not None:
            try:
                size = path.stat().st_size
            except OSError as exc:
                return ScanItem(_display_path(path, root=root), path.name, "unknown", "failed", 0, error=str(exc)), None, False
            if size > max_file_bytes:
                return ScanItem(_display_path(path, root=root), path.name, "unknown", "skipped", size, error=f"file exceeds --max-file-bytes ({max_file_bytes})"), None, False
        if per_file_timeout_seconds is not None and per_file_timeout_seconds <= 0:
            return _timeout_scan_item(path, root=root, timeout_seconds=per_file_timeout_seconds), None, False
        key = _cache_key(
            path,
            root=root,
            text_bytes=text_bytes,
            metadata_bytes=metadata_bytes,
            pixel_mode=pixel_mode,
            pixel_max_side=pixel_max_side,
            heatmaps=heatmaps,
            model_path=model_path,
            per_file_timeout_seconds=per_file_timeout_seconds,
            audio_max_analysis_seconds=audio_max_analysis_seconds,
        )
        cached = cache_items.get(key) if key in initial_cache_keys else None
        if isinstance(cached, dict):
            return _cache_hit_item(cached, path, root), key, True
        item = _analyze_file_with_timeout(
            path,
            root=root,
            text_bytes=text_bytes,
            metadata_bytes=metadata_bytes,
            pixel_mode=pixel_mode,
            pixel_max_side=pixel_max_side,
            heatmaps=heatmaps,
            heatmap_dir=heatmap_dir,
            model_path=model_path,
            per_file_timeout_seconds=per_file_timeout_seconds,
            audio_max_analysis_seconds=audio_max_analysis_seconds,
            cancel_event=cancel_event,
        )
        return item, None if item.status.startswith("timeout_") else key, False

    analyzed: list[tuple[ScanItem, str | None, bool]] = []
    newly_analyzed = 0
    completed_count = 0
    if workers > 1 and len(paths) > 1:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(analyze_one, path) for path in paths]
            for future in as_completed(futures):
                result = future.result()
                _raise_if_cancelled(cancel_event)
                analyzed.append(result)
                item, key, was_cached = result
                completed_count += 1
                if cache is not None and key:
                    cache_items[key] = item.to_json()
                    if not was_cached:
                        newly_analyzed += 1
                _append_item_progress(progress_path, completed_count, len(paths), item, cached=was_cached)
                if cache is not None and checkpoint_every > 0 and newly_analyzed and newly_analyzed % checkpoint_every == 0:
                    _write_scan_cache(cache_path, cache)
    else:
        for path in paths:
            result = analyze_one(path)
            _raise_if_cancelled(cancel_event)
            analyzed.append(result)
            item, key, was_cached = result
            completed_count += 1
            if cache is not None and key:
                cache_items[key] = item.to_json()
                if not was_cached:
                    newly_analyzed += 1
            _append_item_progress(progress_path, completed_count, len(paths), item, cached=was_cached)
            if cache is not None and checkpoint_every > 0 and newly_analyzed and newly_analyzed % checkpoint_every == 0:
                _write_scan_cache(cache_path, cache)

    cached_count = sum(1 for _, _, was_cached in analyzed if was_cached)
    items = [item for item, _, _ in analyzed]
    _raise_if_cancelled(cancel_event)
    if cache is not None:
        for item, key, _ in analyzed:
            if key:
                cache_items[key] = item.to_json()
        _write_scan_cache(cache_path, cache)

    _raise_if_cancelled(cancel_event)
    sorted_items = sort_items(items)
    summary = summarize(sorted_items, capped=capped, cached=cached_count)
    append_progress(progress_path, "finish", summary=summary.to_json())
    return summary, sorted_items


def _raise_if_cancelled(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise ScanCancelledError

def _append_item_progress(path: Path | str | None, index: int, total: int, item: ScanItem, *, cached: bool) -> None:
    append_progress(
        path,
        "item",
        index=index,
        total=total,
        item_path=item.path,
        status=item.status,
        kind=item.kind,
        score=item.result.score if item.result else None,
        risk=item.result.band.value if item.result else item.status,
        cached=cached,
    )


def sort_items(items: list[ScanItem]) -> list[ScanItem]:
    return sorted(items, key=lambda item: (_sort_bucket(item), -(item.result.score if item.result else -1), item.path.lower()))


def summarize(items: list[ScanItem], *, capped: bool, cached: int = 0) -> BatchScanSummary:
    analyzed = [item for item in items if item.status == "analyzed" and item.result]
    return BatchScanSummary(
        total=len(items),
        analyzed=len(analyzed),
        high=sum(1 for item in analyzed if item.result and item.result.band == RiskBand.HIGH),
        medium=sum(1 for item in analyzed if item.result and item.result.band == RiskBand.MEDIUM),
        unknown=sum(1 for item in analyzed if item.result and item.result.band == RiskBand.UNKNOWN),
        low=sum(1 for item in analyzed if item.result and item.result.band == RiskBand.LOW),
        unsupported_or_failed=sum(1 for item in items if item.status not in {"analyzed", "duplicate", "skipped"}),
        capped=capped,
        cached=cached,
        duplicates=sum(1 for item in items if item.status == "duplicate"),
        skipped=sum(1 for item in items if item.status == "skipped"),
    )


def scan_to_json(summary: BatchScanSummary, items: list[ScanItem]) -> dict[str, object]:
    return {"version": SCAN_REPORT_VERSION, "summary": summary.to_json(), "items": [item.to_json() for item in items]}


def scan_to_json_text(summary: BatchScanSummary, items: list[ScanItem]) -> str:
    return json.dumps(scan_to_json(summary, items), ensure_ascii=False, indent=2)


def _sort_bucket(item: ScanItem) -> int:
    if item.status != "analyzed" or not item.result:
        return 4
    return {
        RiskBand.HIGH: 0,
        RiskBand.MEDIUM: 1,
        RiskBand.UNKNOWN: 2,
        RiskBand.LOW: 3,
    }[item.result.band]
