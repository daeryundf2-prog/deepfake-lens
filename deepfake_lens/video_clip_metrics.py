from __future__ import annotations

import math


def build_clip_aggregation(
    rows: list[dict[str, object]],
    *,
    threshold: int,
    temporal_motion_score: int = 0,
    top_k: int = 3,
) -> dict[str, object]:
    scores = [_safe_int(row.get("score")) for row in rows]
    distribution = _score_distribution(scores)
    max_frame_score = max(scores) if scores else 0
    mean_frame_score = round(sum(scores) / len(scores), 2) if scores else 0.0
    top_scores = sorted(scores, reverse=True)[: max(1, top_k)]
    top_k_frame_score = round(sum(top_scores) / len(top_scores), 2) if top_scores else 0.0
    inconsistency_score = max(
        _temporal_inconsistency_score(scores, threshold=threshold),
        max(0, min(100, temporal_motion_score)),
    )
    clip_level_score = int(round(max(float(max_frame_score), top_k_frame_score, float(inconsistency_score))))
    return {
        "frame_score_distribution": distribution,
        "max_frame_score": max_frame_score,
        "top_k_frame_score": top_k_frame_score,
        "mean_frame_score": mean_frame_score,
        "temporal_inconsistency_score": inconsistency_score,
        "clip_level_score": clip_level_score,
        "score_aggregation": "max_frame_topk_mean_temporal_inconsistency",
        "limitations": [
            "Temporal inconsistency is a clip-level triage signal; it is not a standalone manipulation proof.",
        ],
    }


def _temporal_inconsistency_score(scores: list[int], *, threshold: int) -> int:
    if len(scores) < 2:
        return 0
    deltas = [abs(scores[index] - scores[index - 1]) for index in range(1, len(scores))]
    max_delta = max(deltas)
    mean = sum(scores) / len(scores)
    variance = sum((score - mean) ** 2 for score in scores) / len(scores)
    stddev = math.sqrt(variance)
    all_below_threshold = max(scores) < threshold
    if all_below_threshold and max_delta >= 45:
        return min(100, max_delta + 20)
    if max_delta >= 55:
        return min(100, max_delta + 10)
    if all_below_threshold and stddev >= 20:
        return min(100, int(round(stddev * 2.5)))
    if stddev >= 28:
        return min(100, int(round(stddev * 2.0)))
    return 0


def _score_distribution(scores: list[int]) -> dict[str, object]:
    if not scores:
        return {"samples": 0, "min": None, "p25": None, "median": None, "p75": None, "p90": None, "max": None, "mean": None}
    ordered = sorted(scores)
    return {
        "samples": len(ordered),
        "min": ordered[0],
        "p25": _percentile(ordered, 0.25),
        "median": _percentile(ordered, 0.50),
        "p75": _percentile(ordered, 0.75),
        "p90": _percentile(ordered, 0.90),
        "max": ordered[-1],
        "mean": round(sum(ordered) / len(ordered), 2),
    }


def _percentile(values: list[int], fraction: float) -> float:
    if len(values) == 1:
        return float(values[0])
    position = (len(values) - 1) * fraction
    lower = int(position)
    upper = min(len(values) - 1, lower + 1)
    weight = position - lower
    return round(values[lower] * (1.0 - weight) + values[upper] * weight, 2)


def _safe_int(value: object) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(round(value))
    if isinstance(value, str):
        try:
            return int(round(float(value)))
        except ValueError:
            return 0
    return 0
