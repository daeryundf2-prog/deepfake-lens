from __future__ import annotations

import json
import time
from pathlib import Path

from .core import scan_directory
from .performance_metrics import (
    files_per_second,
    media_duration_from_scan_items,
    media_duration_per_second,
    timeout_count_from_scan_items,
)


def run_performance_check(
    folder: Path | str,
    *,
    recursive: bool = True,
    pixel_mode: str = "off",
    workers: int = 1,
    cache_path: Path | None = None,
    hash_db_path: Path | None = None,
    max_files: int = 1000,
    max_file_bytes: int | None = None,
    per_file_timeout_seconds: float | None = None,
) -> dict[str, object]:
    start = time.perf_counter()
    summary, items = scan_directory(
        folder,
        recursive=recursive,
        pixel_mode=pixel_mode,
        workers=workers,
        cache_path=cache_path,
        hash_db_path=hash_db_path,
        dedupe=hash_db_path is not None,
        max_files=max_files,
        max_file_bytes=max_file_bytes,
        per_file_timeout_seconds=per_file_timeout_seconds,
    )
    elapsed = max(0.000001, time.perf_counter() - start)
    media_duration = media_duration_from_scan_items(items)
    return {
        "version": "performance-check-v1",
        "folder": str(Path(folder)),
        "recursive": recursive,
        "pixel_mode": pixel_mode,
        "workers": workers,
        "max_files": max_files,
        "max_file_bytes": max_file_bytes,
        "per_file_timeout_seconds": per_file_timeout_seconds,
        "elapsed_seconds": elapsed,
        "files_per_second": files_per_second(summary.total, elapsed),
        "media_duration_seconds": media_duration,
        "media_duration_per_second": media_duration_per_second(media_duration, elapsed),
        "timeout_count": timeout_count_from_scan_items(items),
        "skipped_count": summary.skipped,
        "summary": summary.to_json(),
        "cache_hit_rate": summary.cached / max(1, summary.total),
        "duplicate_rate": summary.duplicates / max(1, summary.total),
    }


def run_performance_matrix(
    folder: Path | str,
    *,
    recursive: bool = True,
    pixel_modes: list[str] | None = None,
    workers: list[int] | None = None,
    cache_path: Path | None = None,
    hash_db_path: Path | None = None,
    max_files: int = 1000,
    max_file_bytes: int | None = None,
    per_file_timeout_seconds: float | None = None,
    runs: int = 1,
) -> dict[str, object]:
    rows = []
    for pixel_mode in pixel_modes or ["off"]:
        for worker_count in workers or [1]:
            measurements = [
                run_performance_check(
                    folder,
                    recursive=recursive,
                    pixel_mode=pixel_mode,
                    workers=worker_count,
                    cache_path=cache_path,
                    hash_db_path=hash_db_path,
                    max_files=max_files,
                    max_file_bytes=max_file_bytes,
                    per_file_timeout_seconds=per_file_timeout_seconds,
                )
                for _ in range(max(1, runs))
            ]
            rows.append(
                {
                    "pixel_mode": pixel_mode,
                    "workers": worker_count,
                    "runs": len(measurements),
                    "best_files_per_second": max(_float_metric(item, "files_per_second") for item in measurements),
                    "mean_files_per_second": sum(_float_metric(item, "files_per_second") for item in measurements) / len(measurements),
                    "mean_media_duration_per_second": sum(_float_metric(item, "media_duration_per_second") for item in measurements) / len(measurements),
                    "media_duration_seconds": measurements[-1]["media_duration_seconds"],
                    "timeout_count": measurements[-1]["timeout_count"],
                    "skipped_count": measurements[-1]["skipped_count"],
                    "mean_elapsed_seconds": sum(_float_metric(item, "elapsed_seconds") for item in measurements) / len(measurements),
                    "summary": measurements[-1]["summary"],
                    "cache_hit_rate": measurements[-1]["cache_hit_rate"],
                    "duplicate_rate": measurements[-1]["duplicate_rate"],
                }
            )
    return {
        "version": "performance-matrix-v1",
        "folder": str(Path(folder)),
        "recursive": recursive,
        "max_files": max_files,
        "max_file_bytes": max_file_bytes,
        "per_file_timeout_seconds": per_file_timeout_seconds,
        "rows": sorted(rows, key=lambda row: (-_float_metric(row, "mean_files_per_second"), str(row["pixel_mode"]), _int_metric(row, "workers"))),
    }


def write_performance_check(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_performance_markdown(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    rows = _rows(payload)
    lines = [
        "# Deepfake Lens Performance Matrix",
        "",
        "| pixel | workers | runs | mean files/sec | best files/sec | media duration/sec | timeouts | skipped | mean elapsed | cache hit | duplicate |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        if not isinstance(row, dict):
            continue
        lines.append(
            "| {pixel} | {workers} | {runs} | {mean:.2f} | {best:.2f} | {media:.2f} | {timeouts} | {skipped} | {elapsed:.4f} | {cache:.4f} | {dup:.4f} |".format(
                pixel=row.get("pixel_mode", ""),
                workers=_int_metric(row, "workers"),
                runs=_int_metric(row, "runs"),
                mean=_float_metric(row, "mean_files_per_second"),
                best=_float_metric(row, "best_files_per_second"),
                media=_float_metric(row, "mean_media_duration_per_second"),
                timeouts=_int_metric(row, "timeout_count"),
                skipped=_int_metric(row, "skipped_count"),
                elapsed=_float_metric(row, "mean_elapsed_seconds"),
                cache=_float_metric(row, "cache_hit_rate"),
                dup=_float_metric(row, "duplicate_rate"),
            )
        )
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _rows(payload: dict[str, object]) -> list[dict[str, object]]:
    raw_rows = payload.get("rows")
    if not isinstance(raw_rows, list):
        return []
    rows: list[dict[str, object]] = []
    for row in raw_rows:
        if isinstance(row, dict):
            rows.append({str(key): value for key, value in row.items()})
    return rows


def _float_metric(row: dict[str, object], key: str) -> float:
    value = row.get(key)
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return 0.0
    return 0.0


def _int_metric(row: dict[str, object], key: str) -> int:
    value = row.get(key)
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
