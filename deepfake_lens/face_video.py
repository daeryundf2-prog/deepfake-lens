from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from .calibration import quality_metrics
from .datasets import is_negative_label, is_positive_label

FACE_VIDEO_BENCHMARK_VERSION = "face-video-benchmark-v1"
FACE_MANIPULATION_LANE_VERSION = "face-manipulation-lane-v1"


def build_face_manipulation_lane(item: dict[str, object], rows: list[dict[str, object]], *, threshold: int) -> dict[str, object]:
    regions = _face_regions(item.get("face_regions"))
    if not regions:
        return {
            "version": FACE_MANIPULATION_LANE_VERSION,
            "lane": "face_manipulation_specialist",
            "available": False,
            "face_detected": False,
            "evidence_class": "not_applicable",
            "predicted": "not_applicable",
            "score": 0,
            "threshold": threshold,
            "score_contribution_allowed": False,
            "limitations": ["no_face_detected_face_manipulation_lane_not_applicable"],
        }
    score = max(_int_value(region.get("score")) for region in regions)
    label = str(item.get("label") or "unknown")
    predicted = "ai" if score >= threshold else "real"
    positive = is_positive_label(label)
    negative = is_negative_label(label)
    return {
        "version": FACE_MANIPULATION_LANE_VERSION,
        "lane": "face_manipulation_specialist",
        "available": True,
        "face_detected": True,
        "evidence_class": "face_manipulation_signal" if positive else "face_authenticity_reference",
        "manipulation_type": _manipulation_type(item),
        "face_count": len(regions),
        "frame_count": len(rows),
        "score": score,
        "threshold": threshold,
        "predicted": predicted if positive or negative else "",
        "correct": (predicted == "ai") == positive if positive or negative else False,
        "score_contribution_allowed": False,
        "limitations": ["specialist lane is sample-only until held-out face/video gates pass"],
    }


def build_face_video_benchmark(
    videos: list[dict[str, object]],
    *,
    baseline_metrics: dict[str, object],
    threshold: int,
    report_claim_ceiling: str,
) -> dict[str, object]:
    pairs: list[tuple[int, bool]] = []
    by_type: dict[str, list[tuple[int, bool]]] = {}
    not_applicable = 0
    for video in videos:
        lane = _dict_value(video.get("face_manipulation_lane"))
        if lane.get("evidence_class") == "not_applicable":
            not_applicable += 1
            continue
        label = str(video.get("label") or "unknown")
        if not (is_positive_label(label) or is_negative_label(label)):
            continue
        positive = is_positive_label(label)
        score = _int_value(lane.get("score"))
        pairs.append((score, positive))
        by_type.setdefault(str(lane.get("manipulation_type") or "unknown"), []).append((score, positive))
    metrics: dict[str, object] = dict(quality_metrics(pairs, threshold)) if pairs else {"samples": 0}
    claim_ceiling = _claim_ceiling(metrics, report_claim_ceiling)
    return {
        "version": FACE_VIDEO_BENCHMARK_VERSION,
        "lane": "face_manipulation_specialist",
        "claim_ceiling": claim_ceiling,
        "readiness_contribution_allowed": claim_ceiling == "L3",
        "threshold": threshold,
        "metrics": metrics,
        "baseline_metrics": baseline_metrics,
        "metric_delta": _metric_delta(metrics, baseline_metrics),
        "specialist_beats_baseline": _float_value(metrics.get("recall")) > _float_value(baseline_metrics.get("recall")),
        "manipulation_confusion": _manipulation_confusion(by_type, threshold),
        "not_applicable_count": not_applicable,
        "limitations": [
            "No-face videos are not applicable for the face lane and must not be reported as clean.",
            "Face specialist scores cannot raise readiness before held-out sample-count and metric gates pass.",
        ],
    }


def write_face_video_benchmark(path: Path | str, payload: dict[str, object]) -> dict[str, object]:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _claim_ceiling(metrics: Mapping[str, object], report_claim_ceiling: str) -> str:
    positives = _int_value(metrics.get("true_positive")) + _int_value(metrics.get("false_negative"))
    negatives = _int_value(metrics.get("true_negative")) + _int_value(metrics.get("false_positive"))
    l3_metrics = _float_value(metrics.get("false_positive_rate")) <= 0.10
    l3_metrics = l3_metrics and _float_value(metrics.get("auroc")) >= 0.75
    l3_metrics = l3_metrics and _float_value(metrics.get("average_precision")) >= 0.75
    if report_claim_ceiling != "sample-only" and positives >= 100 and negatives >= 100 and l3_metrics:
        return "L3"
    return "sample-only" if _has_samples(metrics) else "unsupported"


def _has_samples(metrics: Mapping[str, object]) -> bool:
    return _int_value(metrics.get("samples")) > 0


def _metric_delta(metrics: Mapping[str, object], baseline: Mapping[str, object]) -> dict[str, object]:
    return {
        "version": "face-video-metric-delta-v1",
        "baseline_lane": "video_frame_temporal_baseline",
        "candidate_lane": "face_manipulation_specialist",
        "recall_delta": _delta(metrics.get("recall"), baseline.get("recall")),
        "false_positive_rate_delta": _delta(metrics.get("false_positive_rate"), baseline.get("false_positive_rate")),
        "false_negative_rate_delta": _delta(metrics.get("false_negative_rate"), baseline.get("false_negative_rate")),
        "auroc_delta": _delta(metrics.get("auroc"), baseline.get("auroc")),
        "average_precision_delta": _delta(metrics.get("average_precision"), baseline.get("average_precision")),
        "claimable_metric_delta": False,
    }


def _manipulation_confusion(by_type: dict[str, list[tuple[int, bool]]], threshold: int) -> dict[str, dict[str, object]]:
    return {key: dict(quality_metrics(pairs, threshold)) for key, pairs in sorted(by_type.items())}


def _manipulation_type(item: dict[str, object]) -> str:
    text = " ".join(str(item.get(key) or "") for key in ("source_label", "generator", "source", "source_family")).lower()
    if "reenact" in text:
        return "face-reenactment"
    if "talk" in text or "lip" in text:
        return "talking-face"
    if "expression" in text or "pose" in text:
        return "expression-pose-reenactment"
    if "background" in text:
        return "background-preserving-manipulation"
    if "swap" in text or is_positive_label(str(item.get("label") or "")):
        return "face-swap"
    return "real-face"


def _face_regions(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _dict_value(value: object) -> dict[str, object]:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _delta(left: object, right: object) -> float | None:
    if left is None or right is None:
        return None
    return _float_value(left) - _float_value(right)


def _float_value(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return 0.0
    try:
        return float(value)
    except ValueError:
        return 0.0


def _int_value(value: object) -> int:
    return int(round(_float_value(value)))
