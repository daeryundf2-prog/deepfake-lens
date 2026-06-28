from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import TypeAlias

JSONValue: TypeAlias = None | bool | int | float | str | list["JSONValue"] | dict[str, "JSONValue"]


def build_batch_smoke_summary(
    *,
    first_report: Path,
    second_report: Path,
    progress_jsonl: Path,
    cache_path: Path,
    guardrails: dict[str, JSONValue],
) -> dict[str, JSONValue]:
    first_payload = _read_json_map(first_report)
    second_payload = _read_json_map(second_report)
    first_summary = _map_value(first_payload.get("summary"))
    second_summary = _map_value(second_payload.get("summary"))
    second_items = _item_maps(second_payload.get("items"))
    status_counts = Counter(str(row.get("status", "unknown")) for row in second_items)
    kind_counts = Counter(str(row.get("kind", "unknown")) for row in second_items)
    cache_payload = _read_json_map(cache_path)
    cache_items = _map_value(cache_payload.get("items"))
    progress_counts = _progress_event_counts(progress_jsonl)
    return {
        "version": "w11-batch-100-smoke-v1",
        "file_count": _int_value(second_summary.get("total")),
        "first_analyzed": _int_value(first_summary.get("analyzed")),
        "first_cached": _int_value(first_summary.get("cached")),
        "rerun_analyzed": _int_value(second_summary.get("analyzed")),
        "rerun_cached": _int_value(second_summary.get("cached")),
        "unsupported_or_failed": _int_value(second_summary.get("unsupported_or_failed")),
        "skipped": _int_value(second_summary.get("skipped")),
        "status_counts": dict(sorted(status_counts.items())),
        "kind_counts": dict(sorted(kind_counts.items())),
        "progress_events": progress_counts,
        "cache_entries": len(cache_items),
        "guardrails": dict(sorted(guardrails.items())),
        "reports": {
            "first": str(first_report),
            "second": str(second_report),
            "progress_jsonl": str(progress_jsonl),
            "cache": str(cache_path),
        },
    }


def _read_json_map(path: Path) -> dict[str, JSONValue]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return _map_value(payload)


def _map_value(value: JSONValue) -> dict[str, JSONValue]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _item_maps(value: JSONValue) -> list[dict[str, JSONValue]]:
    if not isinstance(value, list):
        return []
    return [_map_value(item) for item in value if isinstance(item, dict)]


def _progress_event_counts(path: Path) -> dict[str, JSONValue]:
    counts: Counter[str] = Counter()
    for line in path.read_text(encoding="utf-8").splitlines():
        payload = json.loads(line)
        if isinstance(payload, dict):
            counts[str(payload.get("event", "unknown"))] += 1
    return dict(sorted(counts.items()))


def _int_value(value: JSONValue) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int | float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return 0
    return 0
