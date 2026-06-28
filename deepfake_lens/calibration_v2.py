from __future__ import annotations

import hashlib
import random
from collections.abc import Mapping

from .calibration import quality_metrics


L3_TARGET_FALSE_POSITIVE_RATE = 0.10
ConfidenceIntervalValue = str | int | float | tuple[float, float]


def bootstrap_confidence_intervals(scores: list[tuple[int, bool]], threshold: int, *, iterations: int = 200) -> dict[str, ConfidenceIntervalValue]:
    positives = sum(1 for _, positive in scores if positive)
    negatives = len(scores) - positives
    if positives < 10 or negatives < 10:
        return {
            "status": "insufficient_samples",
            "positive_samples": positives,
            "negative_samples": negatives,
            "minimum_per_class": 10,
        }
    metric_values: dict[str, list[float]] = {
        "auroc": [],
        "average_precision": [],
        "recall": [],
        "false_positive_rate": [],
        "false_negative_rate": [],
        "equal_error_rate": [],
    }
    rng = random.Random(_seed(scores, threshold))
    for _ in range(max(1, iterations)):
        sample = [scores[rng.randrange(len(scores))] for _ in scores]
        metrics = quality_metrics(sample, threshold)
        _append(metric_values["auroc"], metrics.get("auroc"))
        _append(metric_values["average_precision"], metrics.get("average_precision"))
        _append(metric_values["recall"], metrics.get("recall"))
        _append(metric_values["false_positive_rate"], metrics.get("false_positive_rate"))
        _append(metric_values["false_negative_rate"], metrics.get("false_negative_rate"))
        _append(metric_values["equal_error_rate"], _equal_error_rate(sample))
    intervals: dict[str, ConfidenceIntervalValue] = {f"{key}_95ci": _interval(values) for key, values in metric_values.items() if values}
    intervals.update({"status": "computed", "iterations": iterations, "positive_samples": positives, "negative_samples": negatives})
    return intervals


def build_calibration_operating_point(
    *,
    initial_threshold: int,
    active_threshold: int,
    target_false_positive_rate: float,
    threshold_source: str,
    split_filter: list[str],
    auto_threshold: bool,
    auto_threshold_applied: bool,
    auto_threshold_blockers: list[str],
    threshold_operating_points: list[dict[str, object]],
) -> dict[str, object]:
    return {
        "version": "calibration-operating-point-v2",
        "initial_threshold": initial_threshold,
        "active_threshold": active_threshold,
        "target_false_positive_rate": target_false_positive_rate,
        "l3_target_false_positive_rate": L3_TARGET_FALSE_POSITIVE_RATE,
        "threshold_source": threshold_source,
        "threshold_operating_points": threshold_operating_points,
        "auto_threshold": auto_threshold,
        "auto_threshold_applied": auto_threshold_applied,
        "auto_threshold_blockers": auto_threshold_blockers,
        "split_policy": {
            "evaluation_split": split_filter,
            "calibration_split": split_filter if auto_threshold else [],
            "leakage_status": _split_leakage_status(split_filter, auto_threshold=auto_threshold, auto_threshold_applied=auto_threshold_applied),
            "same_split_threshold_claim_allowed": False if _is_test_split(split_filter) and auto_threshold else True,
        },
    }


def build_manual_review_policy(*, confidence_intervals: Mapping[str, ConfidenceIntervalValue], conflicts: list[str] | None = None) -> dict[str, object]:
    return build_conformal_abstention_policy(
        confidence_intervals=confidence_intervals,
        conflicts=conflicts,
    )


def build_conformal_abstention_policy(
    *,
    confidence_intervals: Mapping[str, ConfidenceIntervalValue],
    conflicts: list[str] | None = None,
    low_margin: bool = False,
    out_of_distribution: bool = False,
    model_runtime_gaps: list[str] | None = None,
) -> dict[str, object]:
    reasons = list(conflicts or [])
    if low_margin:
        reasons.append("low_margin")
    if out_of_distribution:
        reasons.append("out_of_distribution")
    for gap in model_runtime_gaps or []:
        reasons.append(f"model_runtime_gap:{gap}")
    status = str(confidence_intervals.get("status", "missing"))
    if status == "insufficient_samples":
        reasons.append("confidence_interval_insufficient_samples")
    for key, value in confidence_intervals.items():
        if key.endswith("_95ci") and _interval_width(value) > 0.50:
            reasons.append(f"{key}_too_wide")
    return {
        "version": "manual-review-policy-v1",
        "required": bool(reasons),
        "reasons": sorted(set(reasons)),
        "abstain_state": "manual_review" if reasons else "not_required",
    }


def same_split_auto_threshold_blocked(split_filter: list[str], *, auto_threshold: bool, calibration_path_loaded: bool) -> bool:
    return bool(auto_threshold and not calibration_path_loaded and _is_test_split(split_filter))


def _split_leakage_status(split_filter: list[str], *, auto_threshold: bool, auto_threshold_applied: bool) -> str:
    if auto_threshold and _is_test_split(split_filter):
        return "blocked_same_split" if not auto_threshold_applied else "same_split_leakage"
    if auto_threshold_applied:
        return "calibrated_on_evaluation_scope"
    return "not_applicable"


def _append(values: list[float], value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return
    values.append(float(value))


def _interval(values: list[float]) -> tuple[float, float]:
    ordered = sorted(values)
    low = ordered[max(0, round((len(ordered) - 1) * 0.025))]
    high = ordered[min(len(ordered) - 1, round((len(ordered) - 1) * 0.975))]
    return (low, high)


def _interval_width(value: ConfidenceIntervalValue) -> float:
    if not isinstance(value, tuple):
        return 0.0
    low, high = value
    return high - low


def _equal_error_rate(scores: list[tuple[int, bool]]) -> float | None:
    positives = [score for score, positive in scores if positive]
    negatives = [score for score, positive in scores if not positive]
    if not positives or not negatives:
        return None
    best_gap = 1.0
    best_eer = 1.0
    for threshold in range(0, 102):
        false_reject_rate = sum(1 for score in positives if score < threshold) / len(positives)
        false_accept_rate = sum(1 for score in negatives if score >= threshold) / len(negatives)
        gap = abs(false_reject_rate - false_accept_rate)
        if gap < best_gap:
            best_gap = gap
            best_eer = (false_reject_rate + false_accept_rate) / 2.0
    return best_eer


def _is_test_split(split_filter: list[str]) -> bool:
    return any(split.lower() in {"test", "heldout", "held-out", "holdout"} for split in split_filter)


def _seed(scores: list[tuple[int, bool]], threshold: int) -> int:
    text = repr((threshold, sorted(scores))).encode("utf-8")
    return int(hashlib.sha256(text).hexdigest()[:16], 16)
