from __future__ import annotations

import json
from pathlib import Path

from deepfake_lens.json_types import float_value, object_list, object_rows, object_value


JsonObject = dict[str, object]
HIGHER_IS_BETTER = ("samples", "recall", "auroc", "average_precision")
LOWER_IS_BETTER = ("equal_error_rate", "false_positive_rate", "false_negative_rate")


def build_metric_delta_report(baseline: Path, current_files: list[Path]) -> JsonObject:
    if not current_files:
        return metric_delta_failure("missing_metric_delta_inputs", "at least one --metric-current file is required")
    baseline_payload = _read_json(baseline)
    baseline_samples = _baseline_sample_counts(baseline_payload)
    baseline_metrics = _best_metrics(_metric_rows(baseline_payload))
    current_rows: list[JsonObject] = []
    for current_file in current_files:
        current_rows.extend(_metric_rows(_read_json(current_file)))
    current_metrics = _best_metrics(current_rows)
    improvements = _metric_improvements(baseline_samples, baseline_metrics, current_metrics)
    return {
        "version": "deepfake-lens-metric-delta-v1",
        "status": "pass" if improvements else "fail",
        "baseline": str(baseline),
        "current_files": [str(path) for path in current_files],
        "blocker_codes": [] if improvements else ["no_metric_improvement"],
        "improvement_kinds": sorted({str(row["kind"]) for row in improvements}),
        "improvements": improvements,
        "baseline_sample_counts": baseline_samples,
        "current_metrics": current_metrics,
    }


def metric_delta_failure(code: str, reason: str) -> JsonObject:
    return {"version": "deepfake-lens-metric-delta-v1", "status": "fail", "blocker_codes": [code], "reason": reason}


def _metric_improvements(
    baseline_samples: dict[str, float],
    baseline_metrics: dict[str, dict[str, float]],
    current_metrics: dict[str, dict[str, float]],
) -> list[JsonObject]:
    improvements: list[JsonObject] = []
    for modality, metrics in sorted(current_metrics.items()):
        baseline_count = baseline_samples.get(modality, 0.0)
        current_count = metrics.get("samples", 0.0)
        if current_count > baseline_count:
            improvements.append({"modality": modality, "kind": "sample_count", "baseline": baseline_count, "current": current_count})
        previous = baseline_metrics.get(modality, {})
        improvements.extend(_field_improvements(modality, previous, metrics))
    return improvements


def _field_improvements(modality: str, previous: dict[str, float], metrics: dict[str, float]) -> list[JsonObject]:
    improvements: list[JsonObject] = []
    for field in HIGHER_IS_BETTER:
        if field == "samples" or field not in metrics or field not in previous:
            continue
        if metrics[field] > previous[field]:
            improvements.append({"modality": modality, "kind": field, "baseline": previous[field], "current": metrics[field]})
    for field in LOWER_IS_BETTER:
        if field not in metrics or field not in previous:
            continue
        if metrics[field] < previous[field]:
            improvements.append({"modality": modality, "kind": field, "baseline": previous[field], "current": metrics[field]})
    return improvements


def _read_json(path: Path) -> JsonObject:
    payload: object = json.loads(path.read_text(encoding="utf-8"))
    return object_value(payload)


def _metric_rows(payload: JsonObject) -> list[JsonObject]:
    rows = object_rows(payload.get("rows"))
    if rows:
        return rows
    benchmark = object_value(payload.get("benchmark"))
    if benchmark:
        return _metric_rows(benchmark)
    return []


def _baseline_sample_counts(payload: JsonObject) -> dict[str, float]:
    summary = object_value(payload.get("summary"))
    sample_counts = object_value(summary.get("sample_counts")) if summary else object_value(payload.get("sample_counts"))
    if not sample_counts:
        return {}
    return {
        "audio": _sample_count(sample_counts, "audio", "audio_best_samples"),
        "image": _sample_count(sample_counts, "image", "image_best_samples"),
        "video": _sample_count(sample_counts, "video", "video_best_samples"),
    }


def _best_metrics(rows: list[JsonObject]) -> dict[str, dict[str, float]]:
    best: dict[str, dict[str, float]] = {}
    for row in rows:
        modality = _row_modality(row)
        metrics = best.setdefault(modality, {})
        for field in (*HIGHER_IS_BETTER, *LOWER_IS_BETTER):
            value = _float(row.get(field))
            if value == 0.0 and field not in row:
                continue
            if field not in metrics or _is_better(field, value, metrics[field]):
                metrics[field] = value
    return best


def _is_better(field: str, current: float, previous: float) -> bool:
    return current < previous if field in LOWER_IS_BETTER else current > previous


def _float(value: object) -> float:
    return float_value(value)


def _sample_count(sample_counts: JsonObject, media_type: str, legacy_key: str) -> float:
    legacy_value = _float(sample_counts.get(legacy_key))
    by_media_type = object_value(sample_counts.get("by_media_type"))
    if not by_media_type:
        return legacy_value
    media_counts = object_value(by_media_type.get(media_type))
    if not media_counts:
        return legacy_value
    return max(legacy_value, _float(media_counts.get("total")))


def _row_modality(row: JsonObject) -> str:
    direct = row.get("modality") or row.get("media_type") or row.get("lane")
    if isinstance(direct, str) and direct:
        return direct
    row_name = str(row.get("name") or "")
    if "pixel_mode" in row or _row_mentions_image(row):
        return "image"
    if _token_in_text(row_name, "video") or "video_summary" in row:
        return "video"
    if _token_in_text(row_name, "audio") or "audio_summary" in row:
        return "audio"
    return "unknown"


def _row_mentions_image(row: JsonObject) -> bool:
    return _token_in_mapping_keys(row.get("source_datasets"), "image") or _token_in_sequence(row.get("supported_generator_families"), "image")


def _token_in_mapping_keys(value: object, token: str) -> bool:
    rows = object_value(value)
    if not rows:
        return False
    return any(_token_in_text(key, token) for key in rows)


def _token_in_sequence(value: object, token: str) -> bool:
    return any(_token_in_text(str(item), token) for item in object_list(value))


def _token_in_text(value: str, token: str) -> bool:
    return token.lower() in value.lower()
