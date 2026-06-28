from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TypeGuard

from .datasets import is_negative_label, is_positive_label


VIDEO_L3_MIN_POSITIVE_VIDEOS = 100
VIDEO_L3_MIN_NEGATIVE_VIDEOS = 100
VIDEO_L4_MIN_POSITIVE_VIDEOS = 500
VIDEO_L4_MIN_NEGATIVE_VIDEOS = 500
VIDEO_L3_MIN_FRAMES_PER_VIDEO = 3
VIDEO_L3_MAX_FALSE_POSITIVE_RATE = 0.10
VIDEO_L3_MIN_RECALL = 0.50
VIDEO_L3_MIN_AUROC = 0.75
VIDEO_L3_MIN_AVERAGE_PRECISION = 0.75
VIDEO_SAMPLE_ONLY_CEILING = "sample-only"


def build_heldout_video_benchmark(
    videos: Sequence[Mapping[str, object]],
    metrics: Mapping[str, object],
    *,
    threshold: int,
    plan_claim_ceiling: str,
    input_mode: str,
) -> dict[str, object]:
    video_rows = [_mapping(row) for row in videos]
    positive_count = sum(1 for row in video_rows if is_positive_label(str(row.get("label") or "")))
    negative_count = sum(1 for row in video_rows if is_negative_label(str(row.get("label") or "")))
    frame_coverage = _frame_coverage(video_rows)
    temporal_metrics = _temporal_metrics(video_rows)
    blockers = _gate_blockers(
        metrics,
        positive_video_count=positive_count,
        negative_video_count=negative_count,
        frame_coverage=frame_coverage,
        plan_claim_ceiling=plan_claim_ceiling,
        input_mode=input_mode,
    )
    claim_ceiling = _claim_ceiling(
        blockers,
        positive_video_count=positive_count,
        negative_video_count=negative_count,
    )
    binary_metrics_computable = positive_count > 0 and negative_count > 0
    binary_claim_allowed = binary_metrics_computable and not blockers
    metric_eligibility = _metric_eligibility(metrics, binary_metrics_computable=binary_metrics_computable)
    return {
        "version": "heldout-video-benchmark-v1",
        "threshold": threshold,
        "video_count": len(video_rows),
        "positive_video_count": positive_count,
        "negative_video_count": negative_count,
        "frame_count": sum(_int_value(row.get("frame_count")) for row in video_rows),
        "frame_coverage": frame_coverage,
        "temporal_metrics": temporal_metrics,
        "metrics": dict(metrics),
        "l4_metrics": dict(metrics) if claim_ceiling == "L4" else {},
        "metric_eligibility": metric_eligibility,
        "binary_metrics_computable": binary_metrics_computable,
        "binary_claim_allowed": binary_claim_allowed,
        "claim_ceiling": claim_ceiling,
        "blockers": blockers,
        "notes": [
            "Video metrics are aggregated at clip level from bounded frame scores and temporal signals.",
            "This gate supports held-out video triage claims only; it does not prove unsampled full-video manipulation.",
        ],
    }


def _gate_blockers(
    metrics: Mapping[str, object],
    *,
    positive_video_count: int,
    negative_video_count: int,
    frame_coverage: Mapping[str, object],
    plan_claim_ceiling: str,
    input_mode: str,
) -> list[str]:
    blockers: list[str] = []
    if positive_video_count == 0:
        blockers.append("missing_positive_videos")
    if negative_video_count == 0:
        blockers.append("missing_negative_videos")
    if positive_video_count < VIDEO_L3_MIN_POSITIVE_VIDEOS:
        blockers.append(f"positive_video_count_below_{VIDEO_L3_MIN_POSITIVE_VIDEOS}")
    if negative_video_count < VIDEO_L3_MIN_NEGATIVE_VIDEOS:
        blockers.append(f"negative_video_count_below_{VIDEO_L3_MIN_NEGATIVE_VIDEOS}")
    if _int_value(frame_coverage.get("minimum_frames_per_video")) < VIDEO_L3_MIN_FRAMES_PER_VIDEO:
        blockers.append(f"minimum_frames_per_video_below_{VIDEO_L3_MIN_FRAMES_PER_VIDEO}")
    if input_mode == "existing_frame_directory":
        blockers.append("original_video_container_unavailable")
    if plan_claim_ceiling == VIDEO_SAMPLE_ONLY_CEILING:
        blockers.append("plan_claim_ceiling_sample_only")
    _metric_blockers(metrics, blockers)
    return _dedupe(blockers)


def _claim_ceiling(blockers: Sequence[str], *, positive_video_count: int, negative_video_count: int) -> str:
    if blockers:
        return VIDEO_SAMPLE_ONLY_CEILING
    if positive_video_count >= VIDEO_L4_MIN_POSITIVE_VIDEOS and negative_video_count >= VIDEO_L4_MIN_NEGATIVE_VIDEOS:
        return "L4"
    return "L3"


def _metric_eligibility(metrics: Mapping[str, object], *, binary_metrics_computable: bool) -> dict[str, bool]:
    return {
        "auroc": binary_metrics_computable and _float_or_none(metrics.get("auroc")) is not None,
        "average_precision": binary_metrics_computable and _float_or_none(metrics.get("average_precision")) is not None,
        "false_positive_rate": binary_metrics_computable and _float_or_none(metrics.get("false_positive_rate")) is not None,
        "false_negative_rate": binary_metrics_computable and _float_or_none(metrics.get("false_negative_rate")) is not None,
    }


def _metric_blockers(metrics: Mapping[str, object], blockers: list[str]) -> None:
    fpr = _float_or_none(metrics.get("false_positive_rate"))
    if fpr is None:
        blockers.append("false_positive_rate_missing")
    elif fpr > VIDEO_L3_MAX_FALSE_POSITIVE_RATE:
        blockers.append(f"false_positive_rate_above_{VIDEO_L3_MAX_FALSE_POSITIVE_RATE:.2f}")
    recall = _float_or_none(metrics.get("recall"))
    if recall is None:
        blockers.append("recall_missing")
    elif recall < VIDEO_L3_MIN_RECALL:
        blockers.append(f"recall_below_{VIDEO_L3_MIN_RECALL:.2f}")
    auroc = _float_or_none(metrics.get("auroc"))
    if auroc is None:
        blockers.append("auroc_missing")
    elif auroc < VIDEO_L3_MIN_AUROC:
        blockers.append(f"auroc_below_{VIDEO_L3_MIN_AUROC:.2f}")
    average_precision = _float_or_none(metrics.get("average_precision"))
    if average_precision is None:
        blockers.append("average_precision_missing")
    elif average_precision < VIDEO_L3_MIN_AVERAGE_PRECISION:
        blockers.append(f"average_precision_below_{VIDEO_L3_MIN_AVERAGE_PRECISION:.2f}")


def _frame_coverage(videos: Sequence[Mapping[str, object]]) -> dict[str, object]:
    counts = [_int_value(row.get("frame_count")) for row in videos]
    video_count = len(counts)
    minimum = min(counts, default=0)
    total = sum(counts)
    return {
        "video_count": video_count,
        "videos_with_frames": sum(1 for count in counts if count > 0),
        "sampled_frame_count": total,
        "average_frames_per_video": total / video_count if video_count else 0.0,
        "minimum_frames_per_video": minimum,
        "status": "bounded_heldout_frames" if minimum >= VIDEO_L3_MIN_FRAMES_PER_VIDEO else "insufficient_video_frame_coverage",
    }


def _temporal_metrics(videos: Sequence[Mapping[str, object]]) -> dict[str, object]:
    scores = [_int_value(row.get("temporal_inconsistency_score")) for row in videos]
    available_rows = [
        row
        for row in videos
        if _mapping(row.get("temporal_motion")).get("available") is True
    ]
    return {
        "available_video_count": len(available_rows),
        "max_temporal_inconsistency_score": max(scores, default=0),
        "average_temporal_inconsistency_score": sum(scores) / len(scores) if scores else 0.0,
    }


def _mapping(value: object) -> dict[str, object]:
    if not _is_mapping(value):
        return {}
    return {str(key): item for key, item in value.items()}


def _is_mapping(value: object) -> TypeGuard[Mapping[object, object]]:
    return isinstance(value, Mapping)


def _int_value(value: object) -> int:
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


def _float_or_none(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result
