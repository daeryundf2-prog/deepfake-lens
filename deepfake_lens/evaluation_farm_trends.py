from __future__ import annotations

from datetime import datetime
from typing import Final

from .json_types import float_value, int_value, object_rows, object_value, string_list


TREND_METRICS: Final[tuple[str, ...]] = ("recall", "false_positive_rate", "auroc", "average_precision", "equal_error_rate", "samples")
LOWER_IS_WORSE: Final[set[str]] = {"recall", "auroc", "average_precision"}
HIGHER_IS_WORSE: Final[set[str]] = {"false_positive_rate", "equal_error_rate"}


def build_trend_gate(
    config: dict[str, object],
    current: dict[str, object],
    previous: dict[str, object],
    *,
    tolerance: float,
) -> dict[str, object]:
    specs = object_rows(config.get("required_public_benchmarks"))
    if not specs:
        return _legacy_trend_gate(current, previous, tolerance=tolerance)
    current_rows = _benchmark_rows_by_dataset(current)
    previous_rows = _benchmark_rows_by_dataset(previous)
    rows = [_required_public_row(spec, current_rows=current_rows, previous_rows=previous_rows, tolerance=tolerance) for spec in specs if _spec_applies(spec, current_rows, previous_rows)]
    blockers = sorted({blocker for row in rows for blocker in string_list(row.get("blockers"))})
    declines = sorted({decline for row in rows for decline in string_list(row.get("declines"))})
    performance_changes = sorted({item for row in rows for item in string_list(object_value(row.get("change_classification")).get("performance_changes"))})
    accounting_changes = sorted({item for row in rows for item in string_list(object_value(row.get("change_classification")).get("accounting_changes"))})
    missing_required = any("missing_required_artifact" in blocker for blocker in blockers)
    if missing_required:
        gate_status = "blocked_missing_required_artifact"
    else:
        gate_status = "fail" if blockers or declines else "pass"
    return {
        "version": "evaluation-farm-trend-gate-v2",
        "status": gate_status,
        "readiness_uplift_allowed": gate_status == "pass",
        "detector_uplift_claimed": False,
        "declines": declines,
        "blockers": blockers,
        "performance_changes": performance_changes,
        "accounting_changes": accounting_changes,
        "tolerance": tolerance,
        "rows": rows,
        "metrics": list(TREND_METRICS),
        "required_public_benchmarks": specs,
    }


def _legacy_trend_gate(current: dict[str, object], previous: dict[str, object], *, tolerance: float) -> dict[str, object]:
    previous_rows = _legacy_trend_rows(previous)
    if not previous_rows:
        return {
            "version": "evaluation-farm-trend-gate-v1",
            "status": "pass",
            "readiness_uplift_allowed": True,
            "declines": [],
            "blockers": [],
            "tolerance": tolerance,
            "reason": "no_previous_report",
        }
    declines: list[str] = []
    for key, current_metrics in _legacy_trend_rows(current).items():
        old = previous_rows.get(key)
        if old is None:
            continue
        for metric in ["auroc", "average_precision", "recall"]:
            if current_metrics.get(metric, 0.0) < old.get(metric, 0.0) - tolerance:
                declines.append(f"{key}:{metric}")
        if current_metrics.get("false_positive_rate", 0.0) > old.get("false_positive_rate", 0.0) + tolerance:
            declines.append(f"{key}:false_positive_rate")
    return {
        "version": "evaluation-farm-trend-gate-v1",
        "status": "pass" if not declines else "fail",
        "readiness_uplift_allowed": not declines,
        "declines": sorted(declines),
        "blockers": [],
        "tolerance": tolerance,
    }


def _required_public_row(
    spec: dict[str, object],
    *,
    current_rows: dict[str, dict[str, object]],
    previous_rows: dict[str, dict[str, object]],
    tolerance: float,
) -> dict[str, object]:
    dataset = str(spec.get("dataset") or spec.get("name") or "")
    modality = str(spec.get("modality") or "image")
    key = _dataset_key(modality, dataset)
    current = current_rows.get(key)
    previous = previous_rows.get(key)
    metrics = _metric_deltas(current, previous)
    declines = _metric_declines(modality, dataset, metrics, tolerance=tolerance, recall_only=bool(spec.get("recall_only")))
    change_classification = _change_classification(modality, dataset, metrics, recall_only=bool(spec.get("recall_only")))
    blockers = [f"{item}_regressed" for item in declines]
    if bool(spec.get("required")) and current is None:
        blockers.append(f"{modality}:{dataset}:missing_required_artifact")
    if current is not None and previous is not None and _is_stale_artifact(current, previous):
        blockers.append(f"{modality}:{dataset}:stale_required_artifact")
    row_status = _row_status(blockers, declines)
    return {
        "dataset": dataset,
        "modality": modality,
        "required": bool(spec.get("required")),
        "when_available": bool(spec.get("when_available")),
        "recall_only": bool(spec.get("recall_only")),
        "status": row_status,
        "readiness_uplift_allowed": row_status == "pass",
        "current_artifact_id": "" if current is None else str(current.get("artifact_id") or ""),
        "previous_artifact_id": "" if previous is None else str(previous.get("artifact_id") or ""),
        "current_generated_at": "" if current is None else str(current.get("generated_at") or ""),
        "previous_generated_at": "" if previous is None else str(previous.get("generated_at") or ""),
        "metrics": metrics,
        "change_classification": change_classification,
        "declines": declines,
        "blockers": sorted(set(blockers)),
    }


def _spec_applies(spec: dict[str, object], current_rows: dict[str, dict[str, object]], previous_rows: dict[str, dict[str, object]]) -> bool:
    if bool(spec.get("required")):
        return True
    dataset = str(spec.get("dataset") or spec.get("name") or "")
    modality = str(spec.get("modality") or "image")
    key = _dataset_key(modality, dataset)
    return bool(spec.get("when_available")) and (key in current_rows or key in previous_rows)


def _benchmark_rows_by_dataset(report: dict[str, object]) -> dict[str, dict[str, object]]:
    rows: dict[str, dict[str, object]] = {}
    for benchmark in object_rows(report.get("benchmarks")):
        dataset = str(benchmark.get("pack_name") or benchmark.get("dataset") or benchmark.get("name") or "")
        modality = str(benchmark.get("modality") or "image")
        if dataset:
            rows[_dataset_key(modality, dataset)] = benchmark
    return rows


def _metric_deltas(current: dict[str, object] | None, previous: dict[str, object] | None) -> dict[str, object]:
    current_values = _metric_values(current)
    previous_values = _metric_values(previous)
    metrics: dict[str, object] = {}
    for metric in TREND_METRICS:
        current_metric = current_values.get(metric)
        previous_metric = previous_values.get(metric)
        delta = None if current_metric is None or previous_metric is None else current_metric - previous_metric
        metrics[metric] = {"current": current_metric, "previous": previous_metric, "delta": delta}
    return metrics


def _metric_values(benchmark: dict[str, object] | None) -> dict[str, float | None]:
    if benchmark is None:
        return {metric: None for metric in TREND_METRICS}
    row = _best_metric_row(benchmark)
    return {
        "recall": _optional_float(row.get("recall")),
        "false_positive_rate": _optional_float(row.get("false_positive_rate")),
        "auroc": _optional_float(row.get("auroc")),
        "average_precision": _optional_float(row.get("average_precision")),
        "equal_error_rate": _optional_float(row.get("equal_error_rate")),
        "samples": float(_sample_count(row)),
    }


def _metric_declines(
    modality: str,
    dataset: str,
    metrics: dict[str, object],
    *,
    tolerance: float,
    recall_only: bool,
) -> list[str]:
    declines: list[str] = []
    for metric in TREND_METRICS:
        if metric == "samples":
            continue
        if recall_only and metric not in {"recall", "samples"}:
            continue
        payload = object_value(metrics.get(metric))
        current = _optional_float(payload.get("current"))
        previous = _optional_float(payload.get("previous"))
        if current is None or previous is None:
            continue
        if _metric_regressed(metric, current=current, previous=previous, tolerance=tolerance):
            declines.append(f"{modality}:{dataset}:{metric}")
    return declines


def _change_classification(modality: str, dataset: str, metrics: dict[str, object], *, recall_only: bool) -> dict[str, object]:
    performance_changes: list[str] = []
    accounting_changes: list[str] = []
    for metric in TREND_METRICS:
        if recall_only and metric not in {"recall", "samples"}:
            continue
        payload = object_value(metrics.get(metric))
        current = _optional_float(payload.get("current"))
        previous = _optional_float(payload.get("previous"))
        if current is None or previous is None or current == previous:
            continue
        key = f"{modality}:{dataset}:{metric}"
        if metric == "samples":
            accounting_changes.append(key)
        else:
            performance_changes.append(key)
    return {
        "performance_changes": performance_changes,
        "accounting_changes": accounting_changes,
    }


def _metric_regressed(metric: str, *, current: float, previous: float, tolerance: float) -> bool:
    if metric in LOWER_IS_WORSE:
        return current < previous - (0.0 if metric == "samples" else tolerance)
    if metric in HIGHER_IS_WORSE:
        return current > previous + tolerance
    return False


def _is_stale_artifact(current: dict[str, object], previous: dict[str, object]) -> bool:
    current_artifact = str(current.get("artifact_id") or "")
    previous_artifact = str(previous.get("artifact_id") or "")
    if current_artifact and current_artifact == previous_artifact:
        return True
    current_time = _parse_datetime(str(current.get("generated_at") or ""))
    previous_time = _parse_datetime(str(previous.get("generated_at") or ""))
    return current_time is not None and previous_time is not None and current_time <= previous_time


def _parse_datetime(value: str) -> datetime | None:
    if not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _best_metric_row(benchmark: dict[str, object]) -> dict[str, object]:
    best = object_value(benchmark.get("best"))
    if best:
        return best
    rows = object_rows(benchmark.get("rows"))
    return rows[0] if rows else {}


def _sample_count(row: dict[str, object]) -> int:
    confusion = object_value(row.get("confusion"))
    count = int_value(confusion.get("true_positive")) + int_value(confusion.get("false_negative"))
    count += int_value(confusion.get("true_negative")) + int_value(confusion.get("false_positive"))
    return count if count else int_value(row.get("samples"))


def _legacy_trend_rows(report: dict[str, object]) -> dict[str, dict[str, float]]:
    rows: dict[str, dict[str, float]] = {}
    for benchmark in object_rows(report.get("benchmarks")):
        modality = str(benchmark.get("modality", "unknown"))
        for row in object_rows(benchmark.get("rows")):
            name = str(row.get("name", "unknown"))
            rows[f"{modality}:{name}"] = {metric: float_value(row.get(metric)) for metric in ["auroc", "average_precision", "recall", "false_positive_rate"]}
    return rows


def _row_status(blockers: list[str], declines: list[str]) -> str:
    if any("missing_required_artifact" in blocker for blocker in blockers):
        return "blocked_missing_required_artifact"
    if blockers or declines:
        return "fail"
    return "pass"


def _optional_float(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str) and value.strip():
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _dataset_key(modality: str, dataset: str) -> str:
    return f"{modality.strip().lower()}:{dataset.strip().lower().replace('_', '-')}"
