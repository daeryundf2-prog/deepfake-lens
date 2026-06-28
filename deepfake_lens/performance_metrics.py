from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .core import ScanItem


def files_per_second(count: int, elapsed_seconds: float) -> float:
    return count / max(0.000001, elapsed_seconds)


def media_duration_per_second(duration_seconds: float, elapsed_seconds: float) -> float:
    return duration_seconds / max(0.000001, elapsed_seconds)


def timeout_count_from_scan_items(items: Iterable[ScanItem]) -> int:
    return sum(1 for item in items if item.status.startswith("timeout_"))


def media_duration_from_scan_items(items: Iterable[ScanItem]) -> float:
    duration = 0.0
    for item in items:
        if item.result is None:
            continue
        duration += _audio_duration(item.result.audio_analysis)
        duration += _video_duration(item.result.video_metadata)
    return round(duration, 6)


def media_duration_from_eval_rows(rows: Iterable[dict[str, object]]) -> float:
    duration = 0.0
    for row in rows:
        audio_analysis = row.get("audio_analysis")
        if isinstance(audio_analysis, dict):
            duration += _audio_duration(audio_analysis)
        video_metadata = row.get("video_metadata")
        if isinstance(video_metadata, dict):
            duration += _video_duration(video_metadata)
    return round(duration, 6)


def timeout_count_from_eval_rows(rows: Iterable[dict[str, object]]) -> int:
    return sum(1 for row in rows if str(row.get("status", "")).startswith("timeout_"))


def skipped_count_from_eval_rows(rows: Iterable[dict[str, object]]) -> int:
    return sum(1 for row in rows if str(row.get("status", "")) == "skipped")


def _audio_duration(audio_analysis: dict[str, object]) -> float:
    codec = audio_analysis.get("codec")
    if isinstance(codec, dict):
        duration = _float_or_zero(codec.get("duration_seconds"))
        if duration > 0:
            return duration
    signal = audio_analysis.get("signal")
    if isinstance(signal, dict):
        return _float_or_zero(signal.get("duration_seconds"))
    return 0.0


def _video_duration(video_metadata: dict[str, object]) -> float:
    direct = _float_or_zero(video_metadata.get("duration_seconds"))
    if direct > 0:
        return direct
    fmt = video_metadata.get("format")
    if isinstance(fmt, dict):
        return _float_or_zero(fmt.get("duration"))
    return 0.0


def _float_or_zero(value: object) -> float:
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return 0.0
    return 0.0
