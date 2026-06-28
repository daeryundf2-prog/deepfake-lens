from __future__ import annotations

import json
import math
import re
from pathlib import Path

from .json_types import object_rows, object_value


def build_temporal_consistency_report(scan_payload: dict[str, object], *, threshold: int = 67) -> dict[str, object]:
    rows = _frame_rows(scan_payload)
    groups: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        groups.setdefault(str(row["group"]), []).append(row)

    reports = []
    for group, frames in sorted(groups.items()):
        if len(frames) < 2:
            continue
        ordered = sorted(frames, key=lambda item: (_safe_int(item.get("frame_index")), str(item.get("path") or "")))
        scores = [_safe_int(item.get("score")) for item in ordered]
        deltas = [abs(scores[index] - scores[index - 1]) for index in range(1, len(scores))]
        labels = [score >= threshold for score in scores]
        flips = sum(1 for index in range(1, len(labels)) if labels[index] != labels[index - 1])
        mean = sum(scores) / len(scores)
        variance = sum((score - mean) ** 2 for score in scores) / len(scores)
        max_delta = max(deltas) if deltas else 0
        flagged = max_delta >= 35 or flips >= 2 or variance**0.5 >= 20
        reports.append(
            {
                "group": group,
                "frame_count": len(ordered),
                "claim_ceiling": "sample-only",
                "sampling_coverage": {
                    "status": "frame_scan_only_unknown_video_coverage",
                    "sampled_frame_count": len(ordered),
                    "frame_triage_only": True,
                },
                "mean_score": round(mean, 2),
                "min_score": min(scores),
                "max_score": max(scores),
                "score_stddev": round(math.sqrt(variance), 2),
                "max_adjacent_delta": max_delta,
                "prediction_flips": flips,
                "threshold": threshold,
                "flagged": flagged,
                "sample_frames": ordered[:8],
                "top_frames": sorted(ordered, key=lambda item: _safe_int(item.get("score")), reverse=True)[:5],
                "limitations": [
                    "frame_triage_only",
                    "Temporal consistency report has frame scan evidence, not original full-video coverage.",
                ],
            }
        )
    reports.sort(key=lambda item: (not bool(item.get("flagged")), -_safe_int(item.get("max_adjacent_delta")), str(item.get("group") or "")))
    return {
        "version": "temporal-consistency-report-v1",
        "claim_ceiling": "sample-only",
        "threshold": threshold,
        "frame_rows": len(rows),
        "group_count": len(reports),
        "flagged_groups": sum(1 for item in reports if item["flagged"]),
        "groups": reports,
        "limitations": [
            "frame_triage_only",
            "sampled_frame_coverage_insufficient_for_full_video_proof",
        ],
        "notes": [
            "Run this after video frame extraction and a recursive scan of the frame directory.",
            "Large adjacent jumps or repeated real/AI flips often mean manual frame review is needed.",
        ],
    }


def write_temporal_consistency_report(path: Path | str, scan_payload: dict[str, object], *, threshold: int = 67) -> dict[str, object]:
    payload = build_temporal_consistency_report(scan_payload, threshold=threshold)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _frame_rows(scan_payload: dict[str, object]) -> list[dict[str, object]]:
    items = object_rows(scan_payload.get("items"))
    rows = []
    for item in items:
        result = object_value(item.get("result"))
        raw_score = result.get("score", item.get("score"))
        score = _optional_int(raw_score)
        path_text = str(item.get("path", ""))
        if score is None or not path_text:
            continue
        path = Path(path_text)
        if path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            continue
        rows.append(
            {
                "path": path_text,
                "group": _group_key(path),
                "frame_index": _frame_index(path),
                "score": score,
                "risk": str(result.get("band", "")),
                "source": str(result.get("source_attribution_label") or ""),
            }
        )
    return rows


def _group_key(path: Path) -> str:
    parent = str(path.parent)
    return parent if parent not in {"", "."} else path.stem.rsplit("-", 1)[0]


def _frame_index(path: Path) -> int:
    match = re.search(r"(?:frame|shot|img|image)?[-_]?(\d{3,})(?=\D*$)", path.stem, flags=re.IGNORECASE)
    if match:
        return int(match.group(1))
    return 0


def _optional_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(round(value))
    if not isinstance(value, str):
        return None
    try:
        return int(round(float(value)))
    except ValueError:
        return None


def _safe_int(value: object) -> int:
    return _optional_int(value) or 0
