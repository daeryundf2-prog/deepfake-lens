from __future__ import annotations

from typing import Final

from .audio_readiness import audio_gate_evidence
from .json_types import JsonObject, float_value, int_value, object_rows, object_value
from .readiness_claim_governance import public_dataset_gate_failed


SCORECARD_VERSION: Final = "deepfake-lens-detector-performance-scorecard-v1"
LANES: Final = ("image", "video", "audio")


def build_detector_performance_scorecard(
    benchmark: JsonObject,
    audio: JsonObject,
    video: JsonObject,
    modality_readiness: dict[str, JsonObject],
    release_gate_blockers: list[JsonObject],
    public_dataset_gate: JsonObject,
) -> JsonObject:
    image_row = _best_image_row(benchmark)
    blocked_gates = _blocked_gates(image_row, audio, video, public_dataset_gate, release_gate_blockers)
    lane_statuses = _lane_statuses(modality_readiness)
    return {
        "version": SCORECARD_VERSION,
        "actual_detector_performance": _actual_detector_performance(lane_statuses, blocked_gates, release_gate_blockers),
        "pipeline_repeatability": _pipeline_repeatability(benchmark),
        "sample_counts": {
            "image": _image_sample_counts(image_row),
            "video": _media_sample_counts(video),
            "audio": _audio_sample_counts(audio),
        },
        "calibration_quality": {
            "image": _calibration_quality(image_row),
            "video": _metric_quality(object_value(video.get("metrics")), "expected_calibration_error", 0.05),
            "audio": _metric_quality(object_value(audio.get("metrics")), "expected_calibration_error", 0.05),
        },
        "lane_claim_gates": {
            lane: {"status": lane_statuses[lane], "blocked_gates": [gate for gate in blocked_gates if gate.startswith(f"{lane}:")]}
            for lane in LANES
        },
        "blocked_gates": blocked_gates,
    }


def detector_performance_from_scorecard(scorecard: JsonObject) -> JsonObject:
    return object_value(scorecard.get("actual_detector_performance"))


def row_passes_l4(row: JsonObject, independent_review_passed: bool) -> bool:
    return independent_review_passed and not _row_gate_blockers(row, "image", "L4")


def row_passes_l4_5(row: JsonObject, independent_review_passed: bool) -> bool:
    return independent_review_passed and not _row_gate_blockers(row, "image", "L4.5")


def media_passes_l4(payload: JsonObject) -> bool:
    return not _media_gate_blockers(payload, "media", "L4")


def _actual_detector_performance(
    lane_statuses: dict[str, str],
    blocked_gates: list[str],
    release_gate_blockers: list[dict[str, object]],
) -> dict[str, object]:
    if release_gate_blockers:
        return _score(6.0, "blocked-by-release-gate", "release gate blockers prevent detector readiness increase")
    l4_or_better = sum(1 for lane in LANES if lane_statuses[lane] in {"L4", "L4.5"})
    l3_or_better = sum(1 for lane in LANES if lane_statuses[lane] in {"L3", "L4", "L4.5"})
    weak_required_lanes = [gate for gate in blocked_gates if gate.startswith(("video:L3:", "audio:L3:"))]
    if l4_or_better >= 2 and not weak_required_lanes:
        return _score(9.5, "multimodal-L4-gated", f"L4-or-better modality lanes={l4_or_better}")
    if l4_or_better >= 1:
        return _score(8.0, "lane-limited-L4", "one strong lane; weak modality gates remain blocked")
    if l3_or_better >= 1:
        return _score(6.2, "L3-image-lane-pilot", "actual detector evidence remains bounded to image-lane pilot metrics")
    return _score(3.0, "blocked", "no held-out detector lane reaches L3")


def _pipeline_repeatability(benchmark: dict[str, object]) -> dict[str, object]:
    farm = object_value(benchmark.get("public_benchmark_farm"))
    if farm:
        attempts = _int_value(farm.get("validation_attempts"))
        return _score(8.8, "accounting-only", f"public benchmark accounting attempts={attempts}")
    if object_value(benchmark.get("metric_delta")):
        return _score(8.0, "repeatable-metrics", "metric-delta evidence exists; not a detector-performance uplift")
    return _score(5.0, "missing", "repeatability/accounting evidence is missing")


def _blocked_gates(
    image_row: dict[str, object],
    audio: dict[str, object],
    video: dict[str, object],
    public_dataset_gate: dict[str, object],
    release_gate_blockers: list[dict[str, object]],
) -> list[str]:
    gates: list[str] = []
    gates.extend(_row_gate_blockers(image_row, "image", "L4"))
    gates.extend(_row_gate_blockers(image_row, "image", "L4.5"))
    gates.extend(_media_gate_blockers(video, "video", "L3"))
    gates.extend(_media_gate_blockers(video, "video", "L4"))
    gates.extend(_audio_gate_blockers(audio, "audio", "L3"))
    gates.extend(_audio_gate_blockers(audio, "audio", "L4"))
    if public_dataset_gate_failed(public_dataset_gate):
        gates.append("global:commercial:required_public_dataset_gate_failed")
    if release_gate_blockers:
        gates.append("global:release:release_gate_blocked")
    return _dedupe(gates)


def _row_gate_blockers(row: dict[str, object], lane: str, level: str) -> list[str]:
    if not row:
        return [f"{lane}:{level}:metric_basis_missing"]
    match level:
        case "L4":
            return _count_metric_blockers(row, lane, level, 500, 500, 0.90, 0.90, 0.05, 0.20, 0.05)
        case "L4.5":
            blockers = _count_metric_blockers(row, lane, level, 2000, 2000, 0.95, 0.95, 0.02, 0.05, None)
            if _optional_float(row.get("recall_lower_confidence_bound")) < 0.90:
                blockers.append(f"{lane}:{level}:recall_lower_confidence_bound_below_0.90")
            return blockers
        case _:
            return []


def _media_gate_blockers(payload: dict[str, object], lane: str, level: str) -> list[str]:
    metrics = object_value(payload.get("metrics"))
    blockers = [] if metrics else [f"{lane}:{level}:metric_basis_missing"]
    row = {
        "positive_samples": _media_positive_count(payload),
        "negative_samples": _media_negative_count(payload),
        "auroc": metrics.get("auroc"),
        "average_precision": metrics.get("average_precision"),
        "false_positive_rate": metrics.get("false_positive_rate"),
        "false_negative_rate": metrics.get("false_negative_rate"),
        "recall": metrics.get("recall"),
        "expected_calibration_error": metrics.get("expected_calibration_error"),
    }
    match level:
        case "L3":
            blockers.extend(_count_metric_blockers(row, lane, level, 100, 100, 0.75, 0.75, 0.10, None, None))
            return blockers
        case "L4":
            blockers.extend(_count_metric_blockers(row, lane, level, 500, 500, 0.90, 0.90, 0.05, 0.20, 0.05))
            return blockers
        case _:
            return []


def _audio_gate_blockers(payload: dict[str, object], lane: str, level: str) -> list[str]:
    evidence = audio_gate_evidence(payload)
    if evidence.total_samples == 0:
        return [f"{lane}:{level}:metric_basis_missing"]
    metrics = object_value(payload.get("metrics"))
    blockers = [] if metrics else [f"{lane}:{level}:metric_basis_missing"]
    row = {
        "positive_samples": evidence.positive_samples,
        "negative_samples": evidence.negative_samples,
        "auroc": metrics.get("auroc"),
        "average_precision": metrics.get("average_precision"),
        "false_positive_rate": metrics.get("false_positive_rate"),
        "false_negative_rate": metrics.get("false_negative_rate"),
        "recall": metrics.get("recall"),
        "expected_calibration_error": metrics.get("expected_calibration_error"),
    }
    match level:
        case "L3":
            blockers.extend(_count_metric_blockers(row, lane, level, 100, 100, 0.75, 0.75, 0.10, None, None))
            return blockers
        case "L4":
            blockers.extend(_count_metric_blockers(row, lane, level, 500, 500, 0.90, 0.90, 0.05, 0.20, 0.05))
            return blockers
        case _:
            return []


def _count_metric_blockers(
    row: dict[str, object],
    lane: str,
    level: str,
    min_positive: int,
    min_negative: int,
    min_auroc: float,
    min_average_precision: float,
    max_false_positive_rate: float,
    max_false_negative_rate: float | None,
    max_expected_calibration_error: float | None,
) -> list[str]:
    blockers: list[str] = []
    if _positive_count(row) < min_positive:
        blockers.append(f"{lane}:{level}:positive_samples_below_{min_positive}")
    if _negative_count(row) < min_negative:
        blockers.append(f"{lane}:{level}:negative_samples_below_{min_negative}")
    if _optional_float(row.get("auroc")) < min_auroc:
        blockers.append(f"{lane}:{level}:auroc_below_{min_auroc:.2f}")
    if _optional_float(row.get("average_precision")) < min_average_precision:
        blockers.append(f"{lane}:{level}:average_precision_below_{min_average_precision:.2f}")
    if _optional_float(row.get("false_positive_rate")) > max_false_positive_rate:
        blockers.append(f"{lane}:{level}:false_positive_rate_above_{max_false_positive_rate:.2f}")
    if max_false_negative_rate is not None and _false_negative_rate(row) > max_false_negative_rate:
        blockers.append(f"{lane}:{level}:false_negative_rate_above_{max_false_negative_rate:.2f}")
    if max_expected_calibration_error is not None and _optional_float(row.get("expected_calibration_error")) > max_expected_calibration_error:
        blockers.append(f"{lane}:{level}:expected_calibration_error_above_{max_expected_calibration_error:.2f}")
    return blockers


def _best_image_row(benchmark: dict[str, object]) -> dict[str, object]:
    rows = object_rows(benchmark.get("rows"))
    best = max(rows, key=_row_samples, default={})
    if _positive_count(best) and _negative_count(best):
        return best
    image_counts = object_value(object_value(object_value(benchmark.get("sample_counts")).get("by_media_type")).get("image"))
    if not image_counts:
        return best
    enriched = dict(best)
    enriched["positive_samples"] = _int_value(image_counts.get("positive"))
    enriched["negative_samples"] = _int_value(image_counts.get("negative"))
    return enriched


def _lane_statuses(modality_readiness: dict[str, dict[str, object]]) -> dict[str, str]:
    return {lane: str(object_value(modality_readiness.get(lane)).get("status", "")) for lane in LANES}


def _image_sample_counts(row: dict[str, object]) -> dict[str, object]:
    return {"positive": _positive_count(row), "negative": _negative_count(row), "total": _row_samples(row)}


def _media_sample_counts(payload: dict[str, object]) -> dict[str, object]:
    return {"positive": _media_positive_count(payload), "negative": _media_negative_count(payload), "total": _row_samples(payload)}


def _audio_sample_counts(payload: dict[str, object]) -> dict[str, object]:
    evidence = audio_gate_evidence(payload)
    return {"positive": evidence.positive_samples, "negative": evidence.negative_samples, "total": evidence.total_samples}


def _calibration_quality(row: dict[str, object]) -> dict[str, object]:
    return _metric_quality(row, "expected_calibration_error", 0.05)


def _metric_quality(row: dict[str, object], key: str, maximum: float) -> dict[str, object]:
    value = _optional_float(row.get(key))
    status = "passed" if value <= maximum else "blocked"
    return {"status": status, key: value, "maximum": maximum}


def _positive_count(row: dict[str, object]) -> int:
    return _int_value(row.get("positive_samples")) or _int_value(row.get("ai_samples")) or _int_value(row.get("spoof_samples"))


def _negative_count(row: dict[str, object]) -> int:
    return _int_value(row.get("negative_samples")) or _int_value(row.get("real_samples")) or _int_value(row.get("bona_fide_samples"))


def _media_positive_count(payload: dict[str, object]) -> int:
    return _int_value(payload.get("positive_samples")) or _int_value(payload.get("positive_videos")) or _int_value(payload.get("spoof_samples"))


def _media_negative_count(payload: dict[str, object]) -> int:
    return _int_value(payload.get("negative_samples")) or _int_value(payload.get("negative_videos")) or _int_value(payload.get("bonafide_samples"))


def _row_samples(row: dict[str, object]) -> int:
    return max(_int_value(row.get("samples")), _positive_count(row) + _negative_count(row), _int_value(row.get("frame_count")))


def _false_negative_rate(row: dict[str, object]) -> float:
    value = _optional_float(row.get("false_negative_rate"))
    if value > 0.0:
        return value
    recall = _optional_float(row.get("recall"))
    return max(0.0, 1.0 - recall) if recall > 0.0 else 1.0


def _optional_float(value: object) -> float:
    parsed = float_value(value)
    if parsed == 0.0 and value not in (0, 0.0, "0", "0.0"):
        return 1.0
    return parsed


def _score(value: float, status: str, evidence: str) -> dict[str, object]:
    return {"score": round(max(0.0, min(10.0, value)), 1), "status": status, "evidence": evidence}


def _dedupe(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _int_value(value: object) -> int:
    return int_value(value)
