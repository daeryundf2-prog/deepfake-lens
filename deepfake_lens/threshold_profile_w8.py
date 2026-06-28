from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from .json_types import float_value, object_value
from .threshold_profile_w8_metrics import ScoreRow, confidence_intervals, metrics

JsonObject = dict[str, object]
FORBIDDEN_THRESHOLD_SPLITS = frozenset({"test", "final", "hidden-final", "evaluation-only"})


def build_threshold_profile(
    *,
    version: str,
    modality: str,
    claim_level: str,
    threshold_source: str,
    target_fpr: float,
    target_recall: float,
    calibration_manifest_path: Path | None,
    calibration_split_names: Sequence[str],
    calibration_rows: Sequence[Mapping[str, object]],
    test_split_names: Sequence[str],
    test_rows: Sequence[Mapping[str, object]],
    baseline_metrics: Mapping[str, float | int | None] | None,
) -> JsonObject:
    parsed_calibration, calibration_blockers = _parse_rows(calibration_rows)
    parsed_test, test_blockers = _parse_rows(test_rows)
    split_policy = _split_policy(threshold_source, calibration_split_names, [row.split for row in parsed_calibration], test_split_names)
    split_blockers = _string_items(split_policy.get("blockers"))
    if _threshold_tuning_blocked(split_blockers):
        search = _blocked_threshold_search(split_blockers)
    else:
        search = _threshold_search(parsed_calibration, target_fpr=target_fpr, target_recall=target_recall)
    active_threshold = _int_field(search, "target_fpr_threshold")
    updated_metrics = metrics(parsed_test, active_threshold)
    intervals = confidence_intervals(parsed_test, active_threshold)
    source_split = _normalized(calibration_split_names)
    held_out_split = _normalized(test_split_names)
    fingerprint = _fingerprint(calibration_manifest_path, calibration_split_names, parsed_calibration)
    metric_delta = _metric_delta(baseline_metrics, updated_metrics)
    blockers = _blockers(split_policy, intervals, metric_delta, calibration_blockers, test_blockers, search)
    status = "blocked" if blockers else "computed"
    return {
        "version": version,
        "status": status,
        "modality": modality,
        "claim_level": claim_level,
        "claim_gate_status": "downgraded" if blockers else "eligible",
        "active_threshold": active_threshold,
        "threshold_source": threshold_source,
        "target_fpr": target_fpr,
        "target_recall": target_recall,
        "source_split": source_split,
        "held_out_split": held_out_split,
        "sample_counts": {
            "calibration": _sample_counts(parsed_calibration),
            "held_out": _sample_counts(parsed_test),
        },
        "calibration_dataset_fingerprint": fingerprint,
        "split_policy": split_policy,
        "threshold_search": search,
        "confidence_intervals": intervals,
        "baseline_metrics": dict(baseline_metrics or {}),
        "updated_metrics": updated_metrics,
        "metric_delta": metric_delta,
        "abstention_profile": _abstention_profile(parsed_test, active_threshold, blockers),
        "update_allowed": not blockers,
        "blockers": blockers,
    }


def write_w8_evidence(output_root: Path, profile: Mapping[str, object]) -> dict[str, Path]:
    output_root.mkdir(parents=True, exist_ok=True)
    threshold_profile = output_root / "threshold-profile.json"
    metric_delta = output_root / "metric-delta.json"
    _write_json(threshold_profile, dict(profile))
    _write_json(metric_delta, object_value(profile.get("metric_delta")))
    return {"threshold_profile": threshold_profile, "metric_delta": metric_delta}


def _parse_rows(rows: Sequence[Mapping[str, object]]) -> tuple[list[ScoreRow], list[str]]:
    parsed: list[ScoreRow] = []
    blockers: list[str] = []
    for row in rows:
        score = row.get("score")
        label = row.get("label")
        if not isinstance(score, int | float) or isinstance(score, bool) or not isinstance(label, bool):
            blockers.append("malformed_rows")
            continue
        parsed.append(ScoreRow(score=max(0.0, min(100.0, float(score))), label=label, split=str(row.get("split", "")), artifact_hash=str(row.get("artifact_hash", ""))))
    return parsed, sorted(set(blockers))


def _threshold_search(rows: Sequence[ScoreRow], *, target_fpr: float, target_recall: float) -> JsonObject:
    if not rows:
        return {"status": "blocked", "blockers": ["missing_calibration_rows"], "target_fpr_threshold": 101, "target_recall_threshold": 101}
    fpr_threshold = 101
    fpr_metrics: JsonObject = {}
    for threshold in range(0, 102):
        threshold_metrics = metrics(rows, threshold)
        if float_value(threshold_metrics.get("fpr")) <= target_fpr:
            if not fpr_metrics or float_value(threshold_metrics.get("recall")) > float_value(fpr_metrics.get("recall")):
                fpr_threshold = threshold
                fpr_metrics = threshold_metrics
    recall_threshold = 101
    recall_metrics: JsonObject = {}
    for threshold in range(101, -1, -1):
        threshold_metrics = metrics(rows, threshold)
        if float_value(threshold_metrics.get("recall")) >= target_recall:
            recall_threshold = threshold
            recall_metrics = threshold_metrics
            break
    blockers = []
    if not fpr_metrics:
        blockers.append("target_fpr_unreachable")
    if not recall_metrics:
        blockers.append("target_recall_unreachable")
    return {
        "status": "blocked" if blockers else "computed",
        "blockers": blockers,
        "target_fpr_threshold": fpr_threshold,
        "target_fpr_metrics": fpr_metrics,
        "target_recall_threshold": recall_threshold,
        "target_recall_metrics": recall_metrics,
    }


def _blocked_threshold_search(blockers: Sequence[str]) -> JsonObject:
    return {
        "status": "blocked",
        "blockers": sorted(set(blockers)),
        "target_fpr_threshold": 101,
        "target_fpr_metrics": {},
        "target_recall_threshold": 101,
        "target_recall_metrics": {},
    }


def _metric_delta(baseline: Mapping[str, float | int | None] | None, updated: Mapping[str, object]) -> JsonObject:
    if baseline is None:
        return {"version": "deepfake-lens-w8-metric-delta-v1", "status": "fail", "blockers": ["missing_baseline_metrics"], "improvements": []}
    blockers = []
    if baseline.get("recall") is None:
        blockers.append("missing_baseline_metric:recall")
    if baseline.get("false_positive_rate") is None and baseline.get("fpr") is None:
        blockers.append("missing_baseline_metric:false_positive_rate")
    improvements = []
    if float_value(updated.get("recall")) > float_value(baseline.get("recall")):
        improvements.append({"metric": "recall", "baseline": float_value(baseline.get("recall")), "updated": float_value(updated.get("recall"))})
    baseline_fpr = float_value(baseline.get("false_positive_rate", baseline.get("fpr")))
    if float_value(updated.get("fpr")) < baseline_fpr:
        improvements.append({"metric": "false_positive_rate", "baseline": baseline_fpr, "updated": float_value(updated.get("fpr"))})
    status = "pass" if improvements and not blockers else "fail"
    return {
        "version": "deepfake-lens-w8-metric-delta-v1",
        "status": status,
        "blockers": blockers if blockers else ([] if improvements else ["no_metric_delta"]),
        "improvements": improvements,
    }


def _split_policy(
    threshold_source: str,
    calibration_splits: Sequence[str],
    calibration_row_splits: Sequence[str],
    test_splits: Sequence[str],
) -> JsonObject:
    normalized_calibration = sorted(set(_normalized(calibration_splits)) | set(_normalized(calibration_row_splits)))
    normalized_test = _normalized(test_splits)
    blockers = []
    if threshold_source.lower() in FORBIDDEN_THRESHOLD_SPLITS or set(normalized_calibration) & FORBIDDEN_THRESHOLD_SPLITS:
        blockers.append("threshold_source_forbidden_split")
    if threshold_source.lower() == "hidden-final" or "hidden-final" in normalized_calibration:
        blockers.append("hidden_final_not_tunable")
    if set(normalized_calibration) & set(normalized_test):
        blockers.append("calibration_test_split_overlap")
    return {
        "calibration_split": normalized_calibration,
        "test_split": normalized_test,
        "source_split": normalized_calibration,
        "held_out_split": normalized_test,
        "hidden_final_split": ["hidden-final"],
        "hidden_final_policy": "report_only",
        "status": "blocked" if blockers else "separate_calibration",
        "blockers": blockers,
    }


def _fingerprint(path: Path | None, splits: Sequence[str], rows: Sequence[ScoreRow]) -> JsonObject:
    row_counts = {split: sum(1 for row in rows if row.split == split) for split in _normalized(splits)}
    artifact_hashes = sorted({row.artifact_hash for row in rows if row.artifact_hash})
    payload: JsonObject = {"manifest_path": str(path) if path else "", "manifest_sha256": _file_sha256(path), "split_names": _normalized(splits), "row_counts": row_counts, "source_artifact_hashes": artifact_hashes}
    payload["sha256"] = _canonical_sha256(payload)
    return payload


def _blockers(split_policy: Mapping[str, object], intervals: Mapping[str, object], metric_delta: Mapping[str, object], calibration_blockers: Sequence[str], test_blockers: Sequence[str], search: Mapping[str, object]) -> list[str]:
    blockers = _string_items(split_policy.get("blockers"))
    blockers.extend(_string_items(intervals.get("blockers")))
    blockers.extend(_string_items(metric_delta.get("blockers")))
    blockers.extend(f"malformed_calibration_rows" if item == "malformed_rows" else f"calibration_{item}" for item in calibration_blockers)
    blockers.extend(f"malformed_test_rows" if item == "malformed_rows" else f"test_{item}" for item in test_blockers)
    blockers.extend(_string_items(search.get("blockers")))
    return sorted(set(blockers))


def _abstention_profile(rows: Sequence[ScoreRow], threshold: int, blockers: Sequence[str]) -> JsonObject:
    low = max(0, threshold - 5)
    high = min(100, threshold + 5)
    band_count = sum(1 for row in rows if low <= row.score <= high)
    return {"version": "w8-abstention-profile-v1", "score_band": {"low": low, "high": high}, "abstain_rate": band_count / max(1, len(rows)), "ood_policy": "abstain_on_unknown_modality_or_source", "blockers": list(blockers)}


def _sample_counts(rows: Sequence[ScoreRow]) -> JsonObject:
    positive = sum(1 for row in rows if row.label)
    negative = len(rows) - positive
    return {"positive": positive, "negative": negative, "total": len(rows)}


def _threshold_tuning_blocked(blockers: Sequence[str]) -> bool:
    return any(blocker in {"threshold_source_forbidden_split", "hidden_final_not_tunable"} for blocker in blockers)


def _normalized(values: Sequence[str]) -> list[str]:
    return sorted({value.strip().lower() for value in values if value.strip()})


def _file_sha256(path: Path | None) -> str:
    if path is None:
        return ""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def _canonical_sha256(payload: object) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(body).hexdigest()


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _int_field(payload: Mapping[str, object], key: str) -> int:
    value = payload.get(key)
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    return 0


def _string_items(value: object) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, str | bytes | bytearray):
        return []
    return [item for item in value if isinstance(item, str)]
