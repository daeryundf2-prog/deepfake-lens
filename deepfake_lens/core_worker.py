from __future__ import annotations

import multiprocessing as mp
import queue as queue_module
from pathlib import Path

from .audio import DEFAULT_MAX_ANALYSIS_SECONDS
from .core_media import _kind_for_path, analyze_file
from .core_models import DEFAULT_METADATA_BYTES, DEFAULT_TEXT_BYTES, ScanItem
from .core_paths import _display_path
from .core_serialization import _scan_item_from_json
from .pixel import DEFAULT_PIXEL_MAX_SIDE


def _analyze_file_with_timeout(
    path: Path,
    *,
    root: Path | None,
    text_bytes: int,
    metadata_bytes: int,
    pixel_mode: str,
    pixel_max_side: int,
    heatmaps: bool,
    heatmap_dir: Path | None,
    model_path: Path | None,
    per_file_timeout_seconds: float | None,
    audio_max_analysis_seconds: float,
) -> ScanItem:
    if per_file_timeout_seconds is None:
        return analyze_file(
            path,
            root=root,
            text_bytes=text_bytes,
            metadata_bytes=metadata_bytes,
            pixel_mode=pixel_mode,
            pixel_max_side=pixel_max_side,
            heatmaps=heatmaps,
            heatmap_dir=heatmap_dir,
            model_path=model_path,
            audio_max_analysis_seconds=audio_max_analysis_seconds,
        )
    if per_file_timeout_seconds <= 0:
        return _timeout_scan_item(path, root=root, timeout_seconds=per_file_timeout_seconds)
    return _analyze_file_in_process(
        path,
        root=root,
        text_bytes=text_bytes,
        metadata_bytes=metadata_bytes,
        pixel_mode=pixel_mode,
        pixel_max_side=pixel_max_side,
        heatmaps=heatmaps,
        heatmap_dir=heatmap_dir,
        model_path=model_path,
        timeout_seconds=per_file_timeout_seconds,
        audio_max_analysis_seconds=audio_max_analysis_seconds,
    )


def _analyze_file_in_process(
    path: Path,
    *,
    root: Path | None,
    text_bytes: int,
    metadata_bytes: int,
    pixel_mode: str,
    pixel_max_side: int,
    heatmaps: bool,
    heatmap_dir: Path | None,
    model_path: Path | None,
    timeout_seconds: float,
    audio_max_analysis_seconds: float,
) -> ScanItem:
    context = mp.get_context("spawn")
    result_queue = context.Queue(maxsize=1)
    config: dict[str, object] = {
        "path": str(path),
        "root": str(root) if root else "",
        "text_bytes": text_bytes,
        "metadata_bytes": metadata_bytes,
        "pixel_mode": pixel_mode,
        "pixel_max_side": pixel_max_side,
        "heatmaps": heatmaps,
        "heatmap_dir": str(heatmap_dir) if heatmap_dir else "",
        "model_path": str(model_path) if model_path else "",
        "audio_max_analysis_seconds": audio_max_analysis_seconds,
    }
    process = context.Process(target=_analyze_file_process_main, args=(config, result_queue))
    process.start()
    process.join(timeout_seconds)
    if process.is_alive():
        process.terminate()
        process.join(1.0)
        if process.is_alive():
            process.kill()
            process.join(1.0)
        return _timeout_scan_item(path, root=root, timeout_seconds=timeout_seconds)
    try:
        payload = result_queue.get_nowait()
    except queue_module.Empty:
        return _failed_worker_item(path, root=root, error=f"analysis worker exited without result (exitcode={process.exitcode})")
    if not isinstance(payload, dict):
        return _failed_worker_item(path, root=root, error="analysis worker returned malformed result")
    item_payload = payload.get("item")
    if payload.get("status") == "ok" and isinstance(item_payload, dict):
        return _scan_item_from_json(item_payload)
    return _failed_worker_item(path, root=root, error=str(payload.get("error") or "analysis worker failed"))


def _analyze_file_process_main(config: dict[str, object], result_queue) -> None:
    try:
        root_text = _config_text(config, "root")
        item = analyze_file(
            Path(_config_text(config, "path")),
            root=Path(root_text) if root_text else None,
            text_bytes=_config_int(config, "text_bytes", DEFAULT_TEXT_BYTES),
            metadata_bytes=_config_int(config, "metadata_bytes", DEFAULT_METADATA_BYTES),
            pixel_mode=_config_text(config, "pixel_mode", default="off"),
            pixel_max_side=_config_int(config, "pixel_max_side", DEFAULT_PIXEL_MAX_SIDE),
            heatmaps=bool(config.get("heatmaps", False)),
            heatmap_dir=_config_path(config, "heatmap_dir"),
            model_path=_config_path(config, "model_path"),
            audio_max_analysis_seconds=_config_float(config, "audio_max_analysis_seconds", DEFAULT_MAX_ANALYSIS_SECONDS),
        )
    except (OSError, RuntimeError, ValueError, ModuleNotFoundError) as exc:
        result_queue.put({"status": "error", "error": str(exc)})
        return
    result_queue.put({"status": "ok", "item": item.to_json()})


def _config_text(config: dict[str, object], key: str, *, default: str = "") -> str:
    value = config.get(key)
    return value if isinstance(value, str) else default


def _config_path(config: dict[str, object], key: str) -> Path | None:
    value = _config_text(config, key)
    return Path(value) if value else None


def _config_int(config: dict[str, object], key: str, default: int) -> int:
    value = config.get(key)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def _config_float(config: dict[str, object], key: str, default: float) -> float:
    value = config.get(key)
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


def _timeout_scan_item(path: Path, *, root: Path | None, timeout_seconds: float) -> ScanItem:
    try:
        size = path.stat().st_size
    except OSError:
        size = 0
    kind = _kind_for_path(path)
    status = "timeout_unsupported" if kind == "unsupported" else "timeout_review_needed"
    return ScanItem(
        _display_path(path, root=root),
        path.name,
        kind,
        status,
        size,
        error=f"file analysis exceeded per-file timeout ({timeout_seconds:g}s)",
    )


def _failed_worker_item(path: Path, *, root: Path | None, error: str) -> ScanItem:
    try:
        size = path.stat().st_size
    except OSError:
        size = 0
    return ScanItem(_display_path(path, root=root), path.name, _kind_for_path(path), "failed", size, error=error)
