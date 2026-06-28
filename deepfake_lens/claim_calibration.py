from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TypeGuard


SAME_SPLIT_AUTO_THRESHOLD_BLOCKER = "same_split_auto_threshold"
MAX_EXPECTED_CALIBRATION_ERROR = 0.05
MAX_FALSE_NEGATIVE_RATE = 0.20
MAX_FALSE_POSITIVE_RATE = 0.10
MIN_RECALL_LOWER_CONFIDENCE_BOUND = 0.80
_AUTO_THRESHOLD_SOURCES = frozenset({"auto", "auto_calibration", "auto_threshold"})
_SAME_SPLIT_LEAKAGE_STATUSES = frozenset({"blocked_same_split", "same_split_leakage", "calibrated_on_evaluation_scope"})


def build_calibration_claim_evidence(
    payload: Mapping[str, object],
    *,
    threshold_source: str,
    split_filter: Sequence[str],
    non_overlapping: bool,
) -> dict[str, object]:
    operating_point = _mapping(payload.get("calibration_operating_point"))
    split_policy = _mapping(operating_point.get("split_policy"))
    auto_threshold_blockers = _string_list(payload.get("auto_threshold_blockers")) or _string_list(operating_point.get("auto_threshold_blockers"))
    calibration_split = _string_list(split_policy.get("calibration_split"))
    evaluation_split = _string_list(split_policy.get("evaluation_split")) or [str(item) for item in split_filter]
    leakage_status = str(split_policy.get("leakage_status", ""))
    auto_threshold = (
        _bool_value(payload.get("auto_threshold"))
        or _bool_value(operating_point.get("auto_threshold"))
        or threshold_source in _AUTO_THRESHOLD_SOURCES
    )
    claim_allowed = split_policy.get("same_split_threshold_claim_allowed")
    same_split_overlap = bool(calibration_split and evaluation_split and not set(calibration_split).isdisjoint(set(evaluation_split)))
    same_split_auto_threshold = bool(
        auto_threshold
        and (
            claim_allowed is False
            or leakage_status in _SAME_SPLIT_LEAKAGE_STATUSES
            or same_split_overlap
            or "auto_threshold_requires_distinct_calibration_split" in auto_threshold_blockers
            or not non_overlapping
        )
    )
    return {
        "auto_threshold": auto_threshold,
        "auto_threshold_applied": _bool_value(payload.get("auto_threshold_applied")) or _bool_value(operating_point.get("auto_threshold_applied")),
        "auto_threshold_blockers": auto_threshold_blockers,
        "threshold_source": threshold_source,
        "calibration_split": calibration_split,
        "evaluation_split": evaluation_split,
        "leakage_status": leakage_status,
        "same_split_threshold_claim_allowed": claim_allowed is not False,
        "same_split_auto_threshold": same_split_auto_threshold,
    }


def calibration_claim_gate_reasons(detection_eval: Mapping[str, object]) -> list[str]:
    calibration_claim = _mapping(detection_eval.get("calibration_claim"))
    reasons: list[str] = []
    if calibration_claim.get("same_split_auto_threshold") is True:
        reasons.append(SAME_SPLIT_AUTO_THRESHOLD_BLOCKER)
    ece = _optional_float(
        detection_eval.get("expected_calibration_error"),
        detection_eval.get("ece"),
    )
    if ece is not None and ece > MAX_EXPECTED_CALIBRATION_ERROR:
        reasons.append(f"expected_calibration_error_above_{MAX_EXPECTED_CALIBRATION_ERROR:.2f}")
    fnr = _optional_float(
        detection_eval.get("false_negative_rate"),
        detection_eval.get("fnr"),
    )
    if fnr is not None and fnr > MAX_FALSE_NEGATIVE_RATE:
        reasons.append(f"false_negative_rate_above_{MAX_FALSE_NEGATIVE_RATE:.2f}")
    fpr = _optional_float(detection_eval.get("false_positive_rate"), detection_eval.get("fpr"))
    if fpr is not None and fpr > MAX_FALSE_POSITIVE_RATE:
        reasons.append(f"false_positive_rate_above_{MAX_FALSE_POSITIVE_RATE:.2f}")
    confidence_intervals = _mapping(detection_eval.get("confidence_intervals"))
    recall_lower = _interval_lower(confidence_intervals.get("recall_95ci"))
    if recall_lower is None:
        recall_lower = _interval_lower(confidence_intervals.get("recall"))
    if recall_lower is not None and recall_lower < MIN_RECALL_LOWER_CONFIDENCE_BOUND:
        reasons.append(f"recall_lower_confidence_bound_below_{MIN_RECALL_LOWER_CONFIDENCE_BOUND:.2f}")
    return _dedupe(reasons)


def _mapping(value: object) -> dict[str, object]:
    if not _is_mapping(value):
        return {}
    return {str(key): item for key, item in value.items()}


def _string_list(value: object) -> list[str]:
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    if not isinstance(value, Sequence) or isinstance(value, (bytes, bytearray)):
        return []
    return [str(item) for item in value if str(item)]


def _bool_value(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y"}
    return False


def _optional_float(*values: object) -> float | None:
    for value in values:
        if isinstance(value, bool):
            continue
        if isinstance(value, int | float):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                continue
    return None


def _interval_lower(value: object) -> float | None:
    if isinstance(value, Sequence) and not isinstance(value, str | bytes | bytearray):
        items = list(value)
        if items:
            return _optional_float(items[0])
    interval = _mapping(value)
    return _optional_float(interval.get("lower"), interval.get("low"))


def _dedupe(values: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _is_mapping(value: object) -> TypeGuard[Mapping[object, object]]:
    return isinstance(value, Mapping)
