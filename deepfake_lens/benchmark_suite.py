from __future__ import annotations

import json
from pathlib import Path

from .benchmark import run_benchmark
from .fusion import FusionProfile
from .json_types import float_value, int_value, object_rows, object_value, string_list


DEFAULT_LEAVE_ONE_DATASET_OUT_SCENARIOS: tuple[dict[str, object], ...] = (
    {"scenario_id": "defactify_to_aigc", "train_datasets": ["Defactify"], "heldout_dataset": "AIGC", "required": True},
    {"scenario_id": "aigc_to_defactify", "train_datasets": ["AIGC"], "heldout_dataset": "Defactify", "required": True},
    {"scenario_id": "mixed_source_to_forgespectrum", "train_datasets": ["Defactify", "AIGC"], "heldout_dataset": "ForgeSpectrum", "required": True},
    {"scenario_id": "mixed_source_to_project1", "train_datasets": ["Defactify", "AIGC"], "heldout_dataset": "Project1", "required": True},
    {"scenario_id": "xaigd_positive_recall_only", "train_datasets": ["Defactify"], "heldout_dataset": "X-AIGD", "required": True, "positive_only": True},
    {"scenario_id": "hard_example_regression", "train_datasets": ["Defactify", "AIGC"], "heldout_dataset": "hard-example-regression", "required": True},
)


def run_benchmark_suite(
    roots: list[Path | str],
    *,
    pixel_modes: list[str],
    model_paths: list[Path | None],
    fusion_profile: FusionProfile | None = None,
    robustness: bool = False,
    localization: bool = False,
    max_files: int | None = None,
) -> dict[str, object]:
    datasets = []
    rows = []
    for root in roots:
        benchmark = run_benchmark(
            root,
            pixel_modes=pixel_modes,
            model_paths=model_paths,
            fusion_profile=fusion_profile,
            robustness=robustness,
            localization=localization,
            max_files=max_files,
        )
        datasets.append({"root": str(Path(root)), "best": benchmark.get("best"), "rows": benchmark.get("rows", [])})
        for row in object_rows(benchmark.get("rows")):
            rows.append({"root": str(Path(root)), **row})
    return {
        "version": "benchmark-suite-v1",
        "dataset_count": len(datasets),
        "robustness": robustness,
        "localization": localization,
        "datasets": datasets,
        "rows": sorted(rows, key=_rank_suite_row),
        "aggregates": _aggregate_rows(rows),
        "best": sorted(rows, key=_rank_suite_row)[0] if rows else None,
        "notes": [
            "Use suite aggregates to compare detector profiles across clean and transformed roots.",
            "Rows marked smoke_only by their quality_gate should not be used for detector quality claims.",
        ],
    }


def write_benchmark_suite(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_leave_one_dataset_out_report(config: dict[str, object], benchmarks: list[dict[str, object]]) -> dict[str, object]:
    spec = object_value(config.get("leave_one_dataset_out"))
    if not bool(spec.get("enabled")):
        return {
            "version": "leave-one-dataset-out-v1",
            "enabled": False,
            "aggregate_status": "not_configured",
            "rows": [],
            "aggregate": {"claimable": False, "blockers": ["not_configured"]},
        }
    min_recall = float_value(spec.get("required_min_recall"), default=0.50)
    scenarios = object_rows(spec.get("scenarios")) or [dict(item) for item in DEFAULT_LEAVE_ONE_DATASET_OUT_SCENARIOS]
    benchmarks_by_pack = _benchmarks_by_pack(benchmarks)
    rows = [_lodo_row(scenario, benchmarks_by_pack=benchmarks_by_pack, min_recall=min_recall) for scenario in scenarios]
    blockers = _lodo_blockers(rows)
    aggregate_status = "candidate" if not blockers else "blocked_when_any_required_lane_fails"
    return {
        "version": "leave-one-dataset-out-v1",
        "enabled": True,
        "required_min_recall": min_recall,
        "aggregate_status": aggregate_status,
        "rows": rows,
        "aggregate": {
            "claimable": aggregate_status == "candidate",
            "blockers": blockers,
            "required_rows": sum(1 for row in rows if bool(row.get("required"))),
            "failed_required_rows": len({blocker.split(":", 1)[0] for blocker in blockers}),
            "notes": [
                "Aggregate claims are blocked when any required held-out dataset lane fails.",
                "Positive-only datasets are recall-only and cannot support binary FPR/AUROC claims by themselves.",
            ],
        },
    }


def _rank_suite_row(row: dict[str, object]) -> tuple[float, float, float]:
    auroc = float_value(row.get("auroc"))
    f1 = float_value(row.get("f1"))
    fpr = float_value(row.get("false_positive_rate"), default=1.0)
    return (-auroc, -f1, fpr)


def _aggregate_rows(rows: list[dict[str, object]]) -> dict[str, object]:
    grouped: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        grouped.setdefault(str(row.get("name", "unknown")), []).append(row)
    aggregates = {}
    for name, members in sorted(grouped.items()):
        aggregates[name] = {
            "datasets": len({str(member.get("root", "")) for member in members}),
            "rows": len(members),
            "samples": sum(int_value(member.get("samples")) for member in members),
            "mean_accuracy": _mean(members, "accuracy"),
            "mean_f1": _mean(members, "f1"),
            "mean_auroc": _mean(members, "auroc"),
            "mean_average_precision": _mean(members, "average_precision"),
            "mean_tpr_at_fpr_5pct": _mean(members, "tpr_at_fpr_5pct"),
            "mean_expected_calibration_error": _mean(members, "expected_calibration_error"),
            "smoke_only_rows": sum(1 for member in members if object_value(member.get("quality_gate")).get("status") == "smoke_only"),
        }
    return aggregates


def _mean(rows: list[dict[str, object]], key: str) -> float | None:
    values = [float_value(row.get(key)) for row in rows if isinstance(row.get(key), (int, float))]
    if not values:
        return None
    return sum(values) / len(values)


def _benchmarks_by_pack(benchmarks: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    rows = {}
    for benchmark in benchmarks:
        pack_name = str(benchmark.get("pack_name") or benchmark.get("dataset") or benchmark.get("name") or "")
        if pack_name:
            rows[_normalize_dataset_name(pack_name)] = benchmark
    return rows


def _lodo_row(
    scenario: dict[str, object],
    *,
    benchmarks_by_pack: dict[str, dict[str, object]],
    min_recall: float,
) -> dict[str, object]:
    scenario_id = str(scenario.get("scenario_id") or scenario.get("id") or "unknown")
    heldout_dataset = str(scenario.get("heldout_dataset") or scenario.get("heldout") or "")
    benchmark = benchmarks_by_pack.get(_normalize_dataset_name(heldout_dataset), {})
    metric_row = _best_metric_row(benchmark)
    sample_counts = _sample_counts(metric_row)
    positive_only = bool(scenario.get("positive_only"))
    recall = _optional_float(metric_row.get("recall"))
    false_positive_rate = None if sample_counts["negative"] == 0 else _optional_float(metric_row.get("false_positive_rate"))
    auroc = None if sample_counts["negative"] == 0 else _optional_float(metric_row.get("auroc"))
    average_precision = _optional_float(metric_row.get("average_precision"))
    blockers = _row_blockers(
        benchmark=benchmark,
        recall=recall,
        sample_counts=sample_counts,
        min_recall=min_recall,
        positive_only=positive_only,
    )
    return {
        "scenario_id": scenario_id,
        "train_datasets": string_list(scenario.get("train_datasets")),
        "heldout_dataset": heldout_dataset,
        "required": bool(scenario.get("required", True)),
        "positive_only": positive_only,
        "split_policy": "train_or_calibration_sources_excluded_from_heldout",
        "profile_id": str(metric_row.get("profile_id") or metric_row.get("name") or ""),
        "samples": sample_counts["total"],
        "positive_samples": sample_counts["positive"],
        "negative_samples": sample_counts["negative"],
        "recall": recall,
        "false_positive_rate": false_positive_rate,
        "auroc": auroc,
        "average_precision": average_precision,
        "confidence_intervals": object_value(metric_row.get("confidence_intervals")),
        "binary_claim_allowed": _binary_claim_allowed(blockers, positive_only=positive_only),
        "claim_status": _claim_status(blockers, positive_only=positive_only),
        "blockers": blockers,
    }


def _best_metric_row(benchmark: dict[str, object]) -> dict[str, object]:
    best = object_value(benchmark.get("best"))
    if best:
        return best
    rows = object_rows(benchmark.get("rows"))
    return rows[0] if rows else {}


def _sample_counts(row: dict[str, object]) -> dict[str, int]:
    confusion = object_value(row.get("confusion"))
    true_positive = int_value(confusion.get("true_positive"))
    false_negative = int_value(confusion.get("false_negative"))
    true_negative = int_value(confusion.get("true_negative"))
    false_positive = int_value(confusion.get("false_positive"))
    positive = true_positive + false_negative
    negative = true_negative + false_positive
    total = positive + negative
    if total == 0:
        total = int_value(row.get("samples"))
    return {"total": total, "positive": positive, "negative": negative}


def _row_blockers(
    *,
    benchmark: dict[str, object],
    recall: float | None,
    sample_counts: dict[str, int],
    min_recall: float,
    positive_only: bool,
) -> list[str]:
    blockers: list[str] = []
    if not benchmark:
        blockers.append("missing_heldout_benchmark")
    if sample_counts["positive"] == 0:
        blockers.append("missing_positive_samples")
    if sample_counts["negative"] == 0:
        blockers.append("missing_negative_samples")
    if recall is None:
        blockers.append("missing_recall")
    elif recall < min_recall:
        blockers.append("recall_below_required_minimum")
    if positive_only and "missing_negative_samples" not in blockers:
        blockers.append("positive_only_recall_row")
    return blockers


def _binary_claim_allowed(blockers: list[str], *, positive_only: bool) -> bool:
    if positive_only:
        return False
    blocking = {"missing_heldout_benchmark", "missing_positive_samples", "missing_negative_samples", "missing_recall", "recall_below_required_minimum"}
    return not any(item in blocking for item in blockers)


def _claim_status(blockers: list[str], *, positive_only: bool) -> str:
    if positive_only or "missing_negative_samples" in blockers:
        return "recall_only"
    return "blocked" if blockers else "candidate"


def _lodo_blockers(rows: list[dict[str, object]]) -> list[str]:
    blockers: list[str] = []
    for row in rows:
        if not bool(row.get("required")):
            continue
        scenario_id = str(row.get("scenario_id") or "unknown")
        row_blockers = string_list(row.get("blockers"))
        for blocker in row_blockers:
            if blocker == "positive_only_recall_row":
                continue
            blockers.append(f"{scenario_id}:{blocker}")
        if not bool(row.get("binary_claim_allowed")) and "missing_negative_samples" not in row_blockers:
            blockers.append(f"{scenario_id}:binary_claim_not_allowed")
    return sorted(set(blockers))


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


def _normalize_dataset_name(value: str) -> str:
    return value.strip().lower().replace("_", "-")
