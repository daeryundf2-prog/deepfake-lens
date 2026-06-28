from __future__ import annotations

import json
from pathlib import Path


FAILURE_LOOP_VERSION = "deepfake-lens-failure-retest-loop-v1"
FAILURE_HARD_EXAMPLE_MANIFEST_VERSION = "deepfake-lens-failure-hard-example-manifest-v1"


def build_failure_retest_report(
    eval_paths: list[Path | str],
    *,
    scan_paths: list[Path | str] | None = None,
    artifact_root: Path | str = "artifacts/failure-loop",
    max_cases: int = 80,
) -> dict[str, object]:
    if not eval_paths:
        raise ValueError("at least one eval path is required")
    if max_cases < 1:
        raise ValueError("max_cases must be at least 1")

    artifact_path = Path(artifact_root)
    eval_reports = [_load_json(path) for path in eval_paths]
    scan_reports = [_load_json(path) for path in (scan_paths or [])]
    datasets = [_dataset_summary(report, Path(path)) for report, path in zip(eval_reports, eval_paths)]
    failures = [_failure_summary(report, Path(path), max_cases=max_cases) for report, path in zip(eval_reports, eval_paths)]
    aggregate = _aggregate_failures(failures)
    recommendations = _recommendations(datasets, failures, aggregate, artifact_path)
    return {
        "version": FAILURE_LOOP_VERSION,
        "artifact_root": str(artifact_path),
        "eval_paths": [str(Path(path)) for path in eval_paths],
        "scan_paths": [str(Path(path)) for path in (scan_paths or [])],
        "datasets": datasets,
        "failures": failures,
        "aggregate": aggregate,
        "scan_evidence": _scan_evidence(scan_reports),
        "recommended_actions": recommendations,
        "notes": [
            "False negatives are the first retraining/retest priority because they represent AI/manipulated media that did not cross the active threshold.",
            "Recommended thresholds are operating-point candidates, not release claims, until they are verified on a held-out split.",
            "Exact generator names remain source hints unless provenance, watermark verification, or held-out source-attribution evidence supports them.",
        ],
    }


def write_failure_retest_report(path: Path | str, payload: dict[str, object]) -> dict[str, object]:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    _ = output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def build_failure_hard_example_manifest(payload: dict[str, object]) -> dict[str, object]:
    failures = _dict_rows(payload.get("failures"))
    items: list[dict[str, object]] = []
    blockers: list[dict[str, object]] = []
    for report in failures:
        eval_path = str(report.get("eval_path", ""))
        root = str(report.get("root", ""))
        manifest_path = str(report.get("manifest_path", ""))
        for failure_mode, rows in (
            ("false_negative", report.get("false_negatives", [])),
            ("false_positive", report.get("false_positives", [])),
        ):
            for row in _dict_rows(rows):
                item = _hard_example_item(row, failure_mode=failure_mode, eval_path=eval_path, root=root, manifest_path=manifest_path)
                row_blockers = _hard_example_blockers(item)
                if row_blockers:
                    blockers.extend(row_blockers)
                items.append(item)
    return {
        "version": FAILURE_HARD_EXAMPLE_MANIFEST_VERSION,
        "manifest_type": "failure-loop-hard-examples",
        "status": "blocked" if blockers else "ready",
        "split_policy": "metadata-only hard-regression review; not a held-out claim basis",
        "items": items,
        "blockers": blockers,
        "grouped_failures": _group_hard_example_failures(items),
        "notes": [
            "This manifest is metadata-only and must not copy source media into git.",
            "Rows without hash, label, source dataset, split, license, or citation stay blocked until reviewed metadata is added.",
            "Hard examples are regression/review material and cannot raise claim strength by themselves.",
        ],
    }


def write_failure_hard_example_manifest(path: Path | str, payload: dict[str, object]) -> dict[str, object]:
    manifest = build_failure_hard_example_manifest(payload)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    _ = output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def write_failure_retest_markdown(path: Path | str, payload: dict[str, object]) -> dict[str, object]:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    aggregate = _dict_value(payload.get("aggregate"))
    failures = _dict_rows(payload.get("failures"))
    actions = _dict_rows(payload.get("recommended_actions"))
    eval_paths = _object_list(payload.get("eval_paths"))
    lines = [
        "# Deepfake Lens Failure Retest Loop",
        "",
        f"- Version: `{payload.get('version', '')}`",
        f"- Eval artifacts: {len(eval_paths)}",
        f"- False negatives: {aggregate.get('false_negative_count', 0)}",
        f"- False positives: {aggregate.get('false_positive_count', 0)}",
        "",
        "## Missed Generators",
        "",
        "| Generator/source | False negatives | Lowest score | Best recommended threshold |",
        "| --- | ---: | ---: | ---: |",
    ]
    for row in _dict_rows(aggregate.get("missed_generators")):
        lines.append(
            f"| {row.get('generator', '')} | {row.get('false_negatives', 0)} | {row.get('lowest_score', '')} | {row.get('best_recommended_threshold', '')} |"
        )
    lines.extend(["", "## Dataset Failures", ""])
    for report in failures:
        lines.extend(
            [
                f"### {report.get('eval_path', '')}",
                "",
                f"- Threshold: {report.get('threshold', '')} ({report.get('threshold_source', '')})",
                f"- Recommended threshold: {report.get('recommended_threshold', '')}",
                f"- False negatives: {report.get('false_negative_count', 0)}",
                f"- False positives: {report.get('false_positive_count', 0)}",
                "",
            ]
    )
    lines.extend(["## Next Commands", ""])
    for action in actions:
        lines.append(f"- `{action.get('command', '')}`")
        reason = str(action.get("reason", "")).strip()
        if reason:
            lines.append(f"  - {reason}")
    _ = output.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return payload


def _load_json(path: Path | str) -> dict[str, object]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} is not a JSON object")
    return _dict_value(payload)


def _dataset_summary(report: dict[str, object], path: Path) -> dict[str, object]:
    dataset = _dict_value(report.get("dataset"))
    metrics = _dict_value(report.get("metrics"))
    readiness = _dict_value(report.get("calibration_readiness"))
    return {
        "eval_path": str(path),
        "root": str(dataset.get("root", "")),
        "total": _int_value(dataset.get("total")),
        "positive": _int_value(dataset.get("positive")),
        "negative": _int_value(dataset.get("negative")),
        "threshold": _int_value(report.get("threshold")),
        "threshold_source": str(report.get("threshold_source", "")),
        "metrics": metrics,
        "calibration_readiness": readiness,
    }


def _failure_summary(report: dict[str, object], path: Path, *, max_cases: int) -> dict[str, object]:
    rows = _failure_rows(report)
    all_false_negatives = [_case(row) for row in rows if _is_positive(row) and str(row.get("predicted", "")) != "ai"]
    all_false_positives = [_case(row) for row in rows if _is_negative(row) and str(row.get("predicted", "")) == "ai"]
    false_negatives = sorted(all_false_negatives, key=lambda row: _int_value(row.get("score")))[:max_cases]
    false_positives = sorted(all_false_positives, key=lambda row: _int_value(row.get("score")), reverse=True)[:max_cases]
    generator_rows: dict[str, list[dict[str, object]]] = {}
    for row in all_false_negatives:
        generator_rows.setdefault(_generator_key(row), []).append(row)
    recommended = _dict_value(report.get("recommended_calibration"))
    metrics_at_recommended = _dict_value(report.get("metrics_at_recommended_threshold"))
    dataset = _dict_value(report.get("dataset"))
    return {
        "eval_path": str(path),
        "root": str(dataset.get("root", "")),
        "manifest_path": str(report.get("manifest_path", "")),
        "threshold": _int_value(report.get("threshold")),
        "threshold_source": str(report.get("threshold_source", "")),
        "recommended_threshold": _optional_int(recommended.get("threshold")),
        "metrics": report.get("metrics", {}) if isinstance(report.get("metrics"), dict) else {},
        "metrics_at_recommended_threshold": metrics_at_recommended,
        "false_negative_count": len(all_false_negatives),
        "false_positive_count": len(all_false_positives),
        "false_negatives": false_negatives,
        "false_positives": false_positives,
        "missed_generators": [
            {
                "generator": generator,
                "false_negatives": len(cases),
                "lowest_score": min(_int_value(case.get("score")) for case in cases),
                "highest_score": max(_int_value(case.get("score")) for case in cases),
                "example_paths": [str(case.get("path", "")) for case in cases[:5]],
            }
            for generator, cases in sorted(generator_rows.items(), key=lambda item: (-len(item[1]), item[0]))
        ],
    }


def _failure_rows(report: dict[str, object]) -> list[dict[str, object]]:
    rows = _dict_rows(report.get("items"))
    if rows:
        return rows
    hard_misses = _dict_value(report.get("hard_misses"))
    collected: list[dict[str, object]] = []
    for failure_mode, predicted in (("false_negative", "real"), ("false_positive", "ai")):
        for row in _dict_rows(hard_misses.get(failure_mode)):
            collected.append(_benchmark_hard_miss_row(row, predicted=predicted))
    return collected


def _benchmark_hard_miss_row(row: dict[str, object], *, predicted: str) -> dict[str, object]:
    source_dataset = _first_text(row, ("source_dataset", "dataset", "source"))
    return {
        **row,
        "predicted": _first_text(row, ("predicted",), default=predicted),
        "source_dataset": source_dataset,
        "source": _first_text(row, ("source",), default=source_dataset),
        "file_sha256": _first_text(row, ("file_sha256", "sha256", "fingerprint", "checksum_sha256")),
        "citation_url": _first_text(row, ("citation_url", "source_citation", "citation")),
        "license": _first_text(row, ("license", "license_name")),
    }


def _aggregate_failures(failures: list[dict[str, object]]) -> dict[str, object]:
    false_negative_count = sum(_int_value(report.get("false_negative_count")) for report in failures)
    false_positive_count = sum(_int_value(report.get("false_positive_count")) for report in failures)
    generator_counts: dict[str, dict[str, object]] = {}
    for report in failures:
        recommended = _optional_int(report.get("recommended_threshold"))
        for row in _dict_rows(report.get("missed_generators")):
            generator = str(row.get("generator", "unknown-generator"))
            current = generator_counts.setdefault(
                generator,
                {"generator": generator, "false_negatives": 0, "lowest_score": None, "best_recommended_threshold": recommended},
            )
            current["false_negatives"] = _int_value(current.get("false_negatives")) + _int_value(row.get("false_negatives"))
            lowest = row.get("lowest_score")
            if lowest is not None:
                current["lowest_score"] = _int_value(lowest) if current.get("lowest_score") is None else min(_int_value(current["lowest_score"]), _int_value(lowest))
            if recommended is not None:
                previous = _int_value(current.get("best_recommended_threshold"))
                current["best_recommended_threshold"] = recommended if not previous else min(previous, recommended)
    return {
        "false_negative_count": false_negative_count,
        "false_positive_count": false_positive_count,
        "missed_generators": sorted(generator_counts.values(), key=lambda row: (-_int_value(row.get("false_negatives")), str(row.get("generator", ""))))[:60],
    }


def _scan_evidence(scan_reports: list[dict[str, object]]) -> dict[str, object]:
    rows: list[dict[str, object]] = []
    for report in scan_reports:
        summary = _dict_value(report.get("summary"))
        rows.append(
            {
                "root": report.get("root", ""),
                "total": summary.get("total", summary.get("files", 0)),
                "verified_provenance_rows": summary.get("verified_provenance_rows", 0),
                "source_hint_rows": summary.get("source_hint_rows", 0),
            }
        )
    return {"scan_count": len(rows), "scans": rows}


def _recommendations(
    datasets: list[dict[str, object]],
    failures: list[dict[str, object]],
    aggregate: dict[str, object],
    artifact_root: Path,
) -> list[dict[str, object]]:
    actions: list[dict[str, object]] = []
    for dataset, failure in zip(datasets, failures):
        root = str(dataset.get("root", ""))
        manifest = str(failure.get("manifest_path", ""))
        if not root:
            continue
        manifest_arg = f" --manifest {manifest}" if manifest else ""
        stem = Path(str(failure.get("eval_path", "eval"))).stem
        actions.append(
            {
                "kind": "auto_threshold_retest",
                "reason": "Retest the same public sample at the recommended operating point before changing model code.",
                "command": f"python -m deepfake_lens eval {root}{manifest_arg} --pixel deep --auto-threshold --json-out {artifact_root / (stem + '-auto-threshold-eval.json')}",
            }
        )
        actions.append(
            {
                "kind": "hard_example_export",
                "reason": "Freeze false negatives/positives for manual review and future training.",
                "command": f"python -m deepfake_lens hard-examples --eval {failure.get('eval_path', '')} --out {artifact_root / (stem + '-hard-examples.json')} --md-out {artifact_root / (stem + '-hard-examples.md')}",
            }
        )
    if _int_value(aggregate.get("false_negative_count")) > 0:
        actions.append(
            {
                "kind": "model_stack",
                "reason": "Pixel-only misses remain; attach verified external detector profiles or a locally trained profile before stronger claims.",
                "command": f"python -m deepfake_lens models --adapter-matrix-out {artifact_root / 'external-detector-adapter-matrix.json'} --validation-suite-out {artifact_root / 'external-detector-validation-suite.json'}",
            }
        )
    return actions


def _case(row: dict[str, object]) -> dict[str, object]:
    keys = (
        "path",
        "label",
        "expected",
        "predicted",
        "predicted_label",
        "score",
        "source",
        "source_dataset",
        "generator",
        "source_label",
        "source_family",
        "source_guess",
        "source_confidence",
        "external_model_score",
        "pixel_score",
        "sha256",
        "file_sha256",
        "fingerprint",
        "checksum_sha256",
        "split",
        "dataset_split",
        "license",
        "license_name",
        "citation_url",
        "citation",
        "source_citation",
        "transform",
        "transform_history",
        "source_permission",
    )
    return {key: row.get(key, "") for key in keys}


def _hard_example_item(
    row: dict[str, object],
    *,
    failure_mode: str,
    eval_path: str,
    root: str,
    manifest_path: str,
) -> dict[str, object]:
    label = _first_text(row, ("label", "expected"))
    predicted = _first_text(row, ("predicted", "predicted_label"))
    source_dataset = _first_text(row, ("source_dataset", "dataset", "source"))
    source_family = _first_text(row, ("source_family", "source_label", "source", "source_guess"))
    generator = _first_text(row, ("generator", "source_label", "source_guess"))
    transform = _first_text(row, ("transform", "transform_history"), default="clean")
    return {
        "path": _first_text(row, ("path",)),
        "file_sha256": _first_text(row, ("file_sha256", "fingerprint", "sha256", "checksum_sha256")),
        "label": label,
        "expected": label,
        "predicted": predicted,
        "score": row.get("score", ""),
        "failure_mode": failure_mode,
        "source_dataset": source_dataset,
        "source": _first_text(row, ("source",), default=source_dataset),
        "source_family": source_family or source_dataset,
        "generator": generator or "unknown-generator",
        "transform": transform,
        "split": _first_text(row, ("split", "dataset_split")),
        "license": _first_text(row, ("license", "license_name")),
        "citation_url": _first_text(row, ("citation_url", "source_citation", "citation")),
        "source_permission": _first_text(row, ("source_permission",)),
        "reason": _failure_reason(failure_mode, label=label, predicted=predicted, score=row.get("score", "")),
        "eval_path": eval_path,
        "review_status": "needs_manual_review",
        "split_assignment": "hard-regression",
        "claim_downgrade": "review_only_not_claim_basis",
        "retest_command": _hard_example_retest_command(root=root, manifest_path=manifest_path),
    }


def _hard_example_blockers(item: dict[str, object]) -> list[dict[str, object]]:
    missing = (
        ("missing_hash", "file_sha256"),
        ("missing_label", "label"),
        ("missing_source_dataset", "source_dataset"),
        ("missing_split", "split"),
        ("missing_license", "license"),
        ("missing_citation", "citation_url"),
    )
    blockers = []
    for code, key in missing:
        if str(item.get(key, "")).strip():
            continue
        blockers.append(
            {
                "code": code,
                "path": item.get("path", ""),
                "failure_mode": item.get("failure_mode", ""),
                "source_dataset": item.get("source_dataset", ""),
            }
        )
    return blockers


def _group_hard_example_failures(items: list[dict[str, object]]) -> dict[str, object]:
    return {
        "by_generator": _count_group(items, key="generator", default="unknown-generator"),
        "by_source_family": _count_group(items, key="source_family", default="unknown-source-family"),
        "by_transform": _count_group(items, key="transform", default="unknown-transform"),
    }


def _count_group(items: list[dict[str, object]], *, key: str, default: str) -> list[dict[str, object]]:
    counts: dict[str, int] = {}
    for item in items:
        value = str(item.get(key, "") or default).strip() or default
        counts[value] = counts.get(value, 0) + 1
    return [{key: value, "count": count} for value, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))]


def _first_text(row: dict[str, object], keys: tuple[str, ...], *, default: str = "") -> str:
    for key in keys:
        value = row.get(key, "")
        if isinstance(value, list):
            value = ",".join(str(item) for item in value if str(item).strip())
        text = str(value or "").strip()
        if text:
            return text
    return default


def _failure_reason(failure_mode: str, *, label: str, predicted: str, score: object) -> str:
    if failure_mode == "false_negative":
        return f"expected {label or 'ai'} but predicted {predicted or 'non-ai'} at score {score}"
    return f"expected {label or 'real'} but predicted {predicted or 'ai'} at score {score}"


def _hard_example_retest_command(*, root: str, manifest_path: str) -> str:
    target = root or "<dataset-root>"
    manifest_arg = f" --manifest {manifest_path}" if manifest_path else ""
    return f"python -m deepfake_lens eval {target}{manifest_arg} --split hard-regression --json-out hard-regression-retest.json"


def _dict_value(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _object_list(value: object) -> list[object]:
    if not isinstance(value, list):
        return []
    return list(value)


def _dict_rows(value: object) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for item in _object_list(value):
        row = _dict_value(item)
        if row:
            rows.append(row)
    return rows


def _int_value(value: object) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(float(value))
        except ValueError:
            return 0
    return 0


def _optional_int(value: object) -> int | None:
    if value is None or value == "":
        return None
    parsed = _int_value(value)
    if parsed <= 0:
        return None
    return parsed


def _is_positive(row: dict[str, object]) -> bool:
    return str(row.get("label", "")).lower() in {"ai", "fake", "synthetic", "generated", "1", "positive"}


def _is_negative(row: dict[str, object]) -> bool:
    return str(row.get("label", "")).lower() in {"real", "human", "camera", "0", "negative"}


def _generator_key(row: dict[str, object]) -> str:
    for key in ("generator", "source_label", "source", "source_guess"):
        value = str(row.get(key, "") or "").strip()
        if value and value not in {"unknown", "unknown-generator", "real", "ai", "출처 단서 없음"}:
            return value
    return "unknown-generator"
