from __future__ import annotations

import multiprocessing as mp
import queue as queue_module
import threading
import time
from multiprocessing.process import BaseProcess
from pathlib import Path
from typing import Final

from .audio import DEFAULT_MAX_ANALYSIS_SECONDS
from .core_media import _kind_for_path, analyze_file
from .core_models import DEFAULT_METADATA_BYTES, DEFAULT_TEXT_BYTES, ScanItem
from .core_paths import _display_path
from .core_serialization import _scan_item_from_json
from .pixel import DEFAULT_PIXEL_MAX_SIDE

DEFAULT_INTERRUPTIBLE_ANALYSIS_CEILING_SECONDS: Final = 3600.0
CANCEL_POLL_SECONDS: Final = 0.05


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
    cancel_event: threading.Event | None = None,
) -> ScanItem:
    if cancel_event is not None and cancel_event.is_set():
        raise ScanCancelledError
    if per_file_timeout_seconds is None and not _requires_process_isolation(
        path,
        pixel_mode=pixel_mode,
        model_path=model_path,
    ):
        item = analyze_file(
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
        if cancel_event is not None and cancel_event.is_set():
            raise ScanCancelledError
        return item
    if per_file_timeout_seconds is not None and per_file_timeout_seconds <= 0:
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
        timeout_seconds=(
            per_file_timeout_seconds
            if per_file_timeout_seconds is not None
            else DEFAULT_INTERRUPTIBLE_ANALYSIS_CEILING_SECONDS
        ),
        audio_max_analysis_seconds=audio_max_analysis_seconds,
        cancel_event=cancel_event,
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
    cancel_event: threading.Event | None,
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
    deadline = time.monotonic() + timeout_seconds
    while process.is_alive() and time.monotonic() < deadline:
        if cancel_event is not None and cancel_event.wait(
            timeout=min(CANCEL_POLL_SECONDS, max(0.0, deadline - time.monotonic()))
        ):
            _terminate_process(process)
            raise ScanCancelledError
        process.join(min(CANCEL_POLL_SECONDS, max(0.0, deadline - time.monotonic())))
    if process.is_alive():
        _terminate_process(process)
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


class ScanCancelledError(RuntimeError):
    pass


def _requires_process_isolation(
    path: Path,
    *,
    pixel_mode: str,
    model_path: Path | None,
) -> bool:
    return _kind_for_path(path) in {"audio", "video"} or pixel_mode != "off" or model_path is not None


def _terminate_process(process: BaseProcess) -> None:
    process.terminate()
    process.join(1.0)
    if process.is_alive():
        process.kill()
        process.join(1.0)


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
