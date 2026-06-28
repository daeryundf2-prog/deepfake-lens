from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Final

from .datasets import is_negative_label, is_positive_label
from .json_types import float_value, int_value, object_rows, object_value

FULL_VIDEO_BENCHMARK_VERSION: Final = "full-video-benchmark-w4-v1"
L3_MIN_POSITIVE_VIDEOS: Final = 100
L3_MIN_NEGATIVE_VIDEOS: Final = 100
L4_MIN_POSITIVE_VIDEOS: Final = 500
L4_MIN_NEGATIVE_VIDEOS: Final = 500
MIN_FULL_VIDEO_FRAMES: Final = 3
MIN_L3_AUROC: Final = 0.75
MIN_L3_AVERAGE_PRECISION: Final = 0.75
MANIPULATION_CATEGORIES: Final = (
    "face_swap",
    "face_reenactment",
    "talking_face",
    "text_to_video",
    "image_to_video",
    "audio_driven_talking_head",
    "edited_real_video",
    "generated_video",
    "unknown",
)


def build_full_video_benchmark(
    video_report: Mapping[str, object],
    *,
    timeline_report: Mapping[str, object] | None = None,
) -> dict[str, object]:
    videos = object_rows(video_report.get("videos"))
    timelines = _timeline_by_path(timeline_report or {})
    positive_count = sum(1 for row in videos if is_positive_label(str(row.get("label") or "")))
    negative_count = sum(1 for row in videos if is_negative_label(str(row.get("label") or "")))
    frame_coverage = _frame_coverage(videos)
    extraction_failures = _extraction_failures(videos)
    container_count = sum(1 for row in videos if _container_available(row, timelines))
    codec_breakdown = _codec_breakdown(videos, timelines)
    metrics = object_value(video_report.get("metrics"))
    blockers = _blockers(
        videos,
        video_report,
        metrics,
        positive_count=positive_count,
        negative_count=negative_count,
        original_container_available_count=container_count,
        frame_coverage=frame_coverage,
    )
    claim_level = _claim_level(positive_count, negative_count, blockers)
    return {
        "version": FULL_VIDEO_BENCHMARK_VERSION,
        "claim_ceiling": claim_level,
        "claim_level": claim_level,
        "readiness_level": claim_level,
        "binary_claim_allowed": claim_level in {"L3", "L4"},
        "video_count": len(videos),
        "positive_video_count": positive_count,
        "negative_video_count": negative_count,
        "frame_count": sum(int_value(row.get("frame_count")) for row in videos),
        "per_video_metric_basis": bool(videos) and _metrics_available(metrics),
        "sample_only": _sample_only(videos, video_report),
        "original_container_available_count": container_count,
        "frame_coverage": frame_coverage,
        "extraction_failures": {"count": len(extraction_failures), "items": extraction_failures},
        "codec_breakdown": codec_breakdown,
        "confidence_intervals": _confidence_intervals(videos, positive_count, negative_count),
        "aggregation_profiles": _aggregation_profiles(videos),
        "manipulation_category_breakdown": _category_breakdown(videos),
        "metrics": dict(metrics),
        "blockers": blockers,
        "reasons": blockers,
        "notes": [
            "W4 full-video claims require per-video evidence from original readable containers.",
            "Positive-only or sample-only local evidence is capped below L3 even when frame scores look good.",
        ],
    }


def _timeline_by_path(timeline_report: Mapping[str, object]) -> dict[str, dict[str, object]]:
    return {str(row.get("path") or ""): row for row in object_rows(timeline_report.get("videos"))}


def _frame_coverage(videos: Sequence[Mapping[str, object]]) -> dict[str, object]:
    counts = [int_value(row.get("frame_count")) for row in videos]
    total = sum(counts)
    video_count = len(counts)
    minimum = min(counts, default=0)
    status = "adequate_full_video_coverage" if video_count > 0 and minimum >= MIN_FULL_VIDEO_FRAMES else "insufficient_frame_coverage"
    return {
        "min": minimum,
        "avg": total / video_count if video_count else 0.0,
        "total": total,
        "status": status,
    }


def _extraction_failures(videos: Sequence[Mapping[str, object]]) -> list[dict[str, object]]:
    failures: list[dict[str, object]] = []
    for row in videos:
        if int_value(row.get("frame_count")) > 0 and str(row.get("predicted") or "") != "unsupported":
            continue
        failures.append({"path": str(row.get("path") or ""), "reason": "no_extracted_frames_or_unsupported_video"})
    return failures


def _container_available(row: Mapping[str, object], timelines: Mapping[str, Mapping[str, object]]) -> bool:
    timeline = timelines.get(str(row.get("path") or ""), {})
    container = object_value(timeline.get("container_metadata"))
    metadata = object_value(row.get("metadata"))
    return bool(container.get("available")) or bool(metadata.get("available"))


def _codec_breakdown(videos: Sequence[Mapping[str, object]], timelines: Mapping[str, Mapping[str, object]]) -> dict[str, object]:
    video_codecs: dict[str, int] = {}
    audio_codecs: dict[str, int] = {}
    unreadable_count = 0
    for row in videos:
        timeline = timelines.get(str(row.get("path") or ""), {})
        timing = object_value(timeline.get("media_timing"))
        if not _container_available(row, timelines):
            unreadable_count += 1
            continue
        _count_values(video_codecs, timing.get("video_codecs"))
        _count_values(audio_codecs, timing.get("audio_codecs"))
    return {"video_codecs": video_codecs, "audio_codecs": audio_codecs, "unreadable_count": unreadable_count}


def _count_values(counts: dict[str, int], value: object) -> None:
    values = value if isinstance(value, list) else []
    for item in values:
        key = str(item)
        if key:
            counts[key] = counts.get(key, 0) + 1


def _confidence_intervals(videos: Sequence[Mapping[str, object]], positive_count: int, negative_count: int) -> dict[str, object]:
    true_positives = sum(1 for row in videos if is_positive_label(str(row.get("label") or "")) and str(row.get("predicted") or "") == "ai")
    false_positives = sum(1 for row in videos if is_negative_label(str(row.get("label") or "")) and str(row.get("predicted") or "") == "ai")
    return {
        "recall": _wilson_interval(true_positives, positive_count, metric="recall"),
        "false_positive_rate": _wilson_interval(false_positives, negative_count, metric="false_positive_rate"),
    }


def _wilson_interval(successes: int, trials: int, *, metric: str) -> dict[str, object]:
    if trials <= 0:
        return {"available": False, "reason": f"{metric}_denominator_unavailable"}
    z = 1.96
    p_hat = successes / trials
    denominator = 1.0 + (z * z / trials)
    center = (p_hat + (z * z / (2.0 * trials))) / denominator
    margin = z * math.sqrt((p_hat * (1.0 - p_hat) / trials) + (z * z / (4.0 * trials * trials))) / denominator
    return {
        "available": True,
        "method": "wilson_95",
        "successes": successes,
        "trials": trials,
        "estimate": round(p_hat, 6),
        "lower": round(max(0.0, center - margin), 6),
        "upper": round(min(1.0, center + margin), 6),
    }


def _aggregation_profiles(videos: Sequence[Mapping[str, object]]) -> dict[str, object]:
    frame_counts = [int_value(row.get("frame_count")) for row in videos]
    return {
        "max": _score_profile(videos, "frame_score"),
        "mean": _score_profile(videos, "mean_frame_score"),
        "noisy_or": _noisy_or_profile(videos),
        "temporal_consistency": _score_profile(videos, "temporal_inconsistency_score"),
        "abstention": {
            "insufficient_frames": sum(1 for count in frame_counts if count < MIN_FULL_VIDEO_FRAMES),
            "minimum_required_frames": MIN_FULL_VIDEO_FRAMES,
        },
    }


def _score_profile(videos: Sequence[Mapping[str, object]], key: str) -> dict[str, object]:
    values = [float_value(row.get(key), default=-1.0) for row in videos]
    known = [value for value in values if value >= 0.0]
    return {"available_count": len(known), "avg": sum(known) / len(known) if known else 0.0, "max": max(known, default=0.0)}


def _noisy_or_profile(videos: Sequence[Mapping[str, object]]) -> dict[str, object]:
    estimates = [1.0 - math.prod((1.0 - min(1.0, max(0.0, float_value(row.get("score")) / 100.0)),)) for row in videos]
    return {"available_count": len(estimates), "avg": sum(estimates) / len(estimates) if estimates else 0.0}


def _category_breakdown(videos: Sequence[Mapping[str, object]]) -> dict[str, int]:
    counts = {category: 0 for category in MANIPULATION_CATEGORIES}
    for row in videos:
        category = str(row.get("manipulation_category") or row.get("category") or "unknown")
        key = category if category in counts else "unknown"
        counts[key] += 1
    return counts


def _blockers(
    videos: Sequence[Mapping[str, object]],
    report: Mapping[str, object],
    metrics: Mapping[str, object],
    *,
    positive_count: int,
    negative_count: int,
    original_container_available_count: int,
    frame_coverage: Mapping[str, object],
) -> list[str]:
    blockers: list[str] = []
    if negative_count == 0:
        blockers.append("missing_negative_videos")
    if positive_count < L3_MIN_POSITIVE_VIDEOS:
        blockers.append("positive_video_count_below_100")
    if negative_count < L3_MIN_NEGATIVE_VIDEOS:
        blockers.append("negative_video_count_below_100")
    if original_container_available_count < len(videos):
        blockers.append("original_video_container_unavailable")
    if str(frame_coverage.get("status") or "") != "adequate_full_video_coverage":
        blockers.append("insufficient_frame_coverage")
    if _sample_only(videos, report):
        blockers.append("sample_only")
    _metric_blockers(metrics, blockers)
    return list(dict.fromkeys(blockers))


def _metric_blockers(metrics: Mapping[str, object], blockers: list[str]) -> None:
    auroc = float_value(metrics.get("auroc"), default=-1.0)
    average_precision = float_value(metrics.get("average_precision"), default=-1.0)
    if auroc < 0.0 or average_precision < 0.0:
        blockers.append("metrics_missing")
    if auroc < 0.0:
        blockers.append("auroc_missing")
    elif auroc < MIN_L3_AUROC:
        blockers.append("auroc_below_0.75")
    if average_precision < 0.0:
        blockers.append("average_precision_missing")
    elif average_precision < MIN_L3_AVERAGE_PRECISION:
        blockers.append("average_precision_below_0.75")


def _metrics_available(metrics: Mapping[str, object]) -> bool:
    return float_value(metrics.get("auroc"), default=-1.0) >= 0.0 and float_value(metrics.get("average_precision"), default=-1.0) >= 0.0


def _sample_only(videos: Sequence[Mapping[str, object]], report: Mapping[str, object]) -> bool:
    if str(report.get("claim_ceiling") or "") == "sample-only":
        return True
    return any(
        str(row.get("claim_ceiling") or "") == "sample-only"
        or bool(object_value(row.get("sampling_coverage")).get("frame_triage_only"))
        or str(object_value(row.get("sampling_coverage")).get("status") or "") != "complete_video_coverage"
        for row in videos
    )


def _claim_level(positive_count: int, negative_count: int, blockers: Sequence[str]) -> str:
    if blockers:
        return "L1"
    if positive_count >= L4_MIN_POSITIVE_VIDEOS and negative_count >= L4_MIN_NEGATIVE_VIDEOS:
        return "L4"
    return "L3"
