from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from . import hard_regression
from .hard_example_metadata import robustness_transform_plan, source_citation
from .hard_example_rows import (
    active_learning_rows,
    confusion_counts,
    current_index,
    dict_rows,
    eval_cases,
    mapping,
    read_json,
    recommendations,
    strings,
)
from .hard_examples import (
    build_hard_example_manifest,
    build_hard_example_public_pack_status,
    build_hard_example_regression,
    build_hard_example_release_notes,
    build_hard_example_split_leakage,
    write_hard_example_markdown_payload,
)

DEFAULT_FINAL_ROOT = Path("artifacts/deepfake-accuracy/final")
DEFAULT_EVAL_FILES = ("hard-regression-seed-eval.json", "image-benchmark.json", "video-frame-eval.json", "holdout-eval.json")
DEFAULT_SOURCE_EVAL_FILES = ("hard-regression-seed-source-eval.json", "source-eval.json", "claim-artifacts/source-eval.json")


def build_hard_regression_report(
    *,
    eval_paths: Sequence[Path | str] | None = None,
    source_eval_paths: Sequence[Path | str] | None = None,
    current_eval_path: Path | str | None = None,
    current_source_eval_path: Path | str | None = None,
    train_manifest_path: Path | str | None = None,
    calibration_manifest_path: Path | str | None = None,
    heldout_manifest_path: Path | str | None = None,
    final_root: Path | str = DEFAULT_FINAL_ROOT,
    max_cases: int = 100,
    public_pack: bool = False,
    label_source: str = "",
    license_name: str = "",
    source_permission: str = "",
    media_type: str = "",
    detector_profile: str = "",
) -> dict[str, object]:
    final_root_path = Path(final_root)
    use_default_inputs = eval_paths is None and source_eval_paths is None
    resolved_eval_paths = _resolved_paths(eval_paths, root=final_root_path, names=DEFAULT_EVAL_FILES if use_default_inputs else ())
    resolved_source_paths = _resolved_paths(source_eval_paths, root=final_root_path, names=DEFAULT_SOURCE_EVAL_FILES if use_default_inputs else ())
    false_positives, false_negatives = _eval_failures(resolved_eval_paths, max_cases=max_cases)
    source_items = _source_items(resolved_source_paths)
    confusions = [row for row in source_items if row.get("correct") is False]
    low_confidence = [row for row in source_items if _is_low_confidence(row)]
    active_rows = _dedupe_rows(active_learning_rows(false_positives, false_negatives, confusions, low_confidence, max_cases=max_cases))
    manifest = build_hard_example_manifest(
        active_rows,
        label_source=label_source,
        license_name=license_name,
        source_permission=source_permission,
        media_type_name=media_type,
        detector_profile=detector_profile,
    )
    partition = hard_regression.partition_hard_regression_items(dict_rows(manifest.get("items")))
    items = partition["items"]
    hard_regression_exclusions = partition["exclusions"]
    manifest["items"] = items
    current_rows = current_index(current_eval_path=current_eval_path, current_source_eval_path=current_source_eval_path)
    regression = build_hard_example_regression(items, current_rows, current_eval_provided=True)
    split_leakage = build_hard_example_split_leakage(
        items,
        train_manifest_path=train_manifest_path,
        calibration_manifest_path=calibration_manifest_path,
        heldout_manifest_path=heldout_manifest_path,
    )
    public_pack_status = build_hard_example_public_pack_status(items, requested=public_pack)
    release_gate = hard_regression.hard_regression_release_gate(split_leakage, public_pack_status, regression, hard_regression_exclusions)
    regression_items = dict_rows(regression.get("items"))
    hard_regression_manifests = hard_regression.build_hard_regression_manifests(items)
    return {
        "version": "deepfake-lens-hard-regression-report-v1",
        "inputs": {
            "eval_paths": [str(path) for path in resolved_eval_paths],
            "source_eval_paths": [str(path) for path in resolved_source_paths],
            "current_eval_path": str(current_eval_path) if current_eval_path else "",
            "current_source_eval_path": str(current_source_eval_path) if current_source_eval_path else "",
            "final_root": str(final_root_path),
        },
        "summary": {
            "false_positives": len(false_positives),
            "false_negatives": len(false_negatives),
            "source_confusions": len(confusions),
            "low_confidence_or_unknown": len(low_confidence),
            "managed_hard_examples": len(items),
            "regression_fixed": sum(1 for item in regression_items if item.get("current_status") == "fixed"),
            "hard_regression_open_failures": hard_regression.hard_regression_open_count(regression),
            "open_hard_classes": hard_regression.hard_regression_open_classes(regression),
            "release_gate_status": release_gate["status"],
        },
        "hard_example_manifest": manifest,
        "hard_regression_manifests": hard_regression_manifests,
        "hard_regression_exclusions": hard_regression_exclusions,
        "robustness_transform_plan": robustness_transform_plan(items),
        "regression": regression,
        "split_leakage": split_leakage,
        "public_pack": public_pack_status,
        "release_gate": release_gate,
        "release_notes": build_hard_example_release_notes(items, regression_items),
        "recommendations": recommendations(confusion_counts(confusions), false_positives, false_negatives, low_confidence),
    }


def write_hard_regression_report(
    path: Path | str,
    *,
    eval_paths: Sequence[Path | str] | None = None,
    source_eval_paths: Sequence[Path | str] | None = None,
    current_eval_path: Path | str | None = None,
    current_source_eval_path: Path | str | None = None,
    train_manifest_path: Path | str | None = None,
    calibration_manifest_path: Path | str | None = None,
    heldout_manifest_path: Path | str | None = None,
    final_root: Path | str = DEFAULT_FINAL_ROOT,
    max_cases: int = 100,
    public_pack: bool = False,
    label_source: str = "",
    license_name: str = "",
    source_permission: str = "",
    media_type: str = "",
    detector_profile: str = "",
) -> dict[str, object]:
    payload = build_hard_regression_report(
        eval_paths=eval_paths,
        source_eval_paths=source_eval_paths,
        current_eval_path=current_eval_path,
        current_source_eval_path=current_source_eval_path,
        train_manifest_path=train_manifest_path,
        calibration_manifest_path=calibration_manifest_path,
        heldout_manifest_path=heldout_manifest_path,
        final_root=final_root,
        max_cases=max_cases,
        public_pack=public_pack,
        label_source=label_source,
        license_name=license_name,
        source_permission=source_permission,
        media_type=media_type,
        detector_profile=detector_profile,
    )
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    _ = output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_hard_regression_markdown(path: Path | str, payload: dict[str, object]) -> None:
    write_hard_example_markdown_payload(path, payload)


def _resolved_paths(paths: Sequence[Path | str] | None, *, root: Path, names: tuple[str, ...]) -> list[Path]:
    if paths:
        return [Path(path) for path in paths]
    return [root / name for name in names if (root / name).exists()]


def _eval_failures(paths: list[Path], *, max_cases: int) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    false_positives: list[dict[str, object]] = []
    false_negatives: list[dict[str, object]] = []
    for path in paths:
        payload = read_json(path)
        positives, negatives = eval_cases(payload, max_cases=max_cases)
        false_positives.extend(_annotated_rows(positives, payload=payload, path=path))
        false_negatives.extend(_annotated_rows(negatives, payload=payload, path=path))
        hard_misses = mapping(payload.get("hard_misses"))
        false_positives.extend(_hard_miss_rows(hard_misses, key="false_positive", payload=payload, path=path))
        false_negatives.extend(_hard_miss_rows(hard_misses, key="false_negative", payload=payload, path=path))
    return _dedupe_rows(false_positives)[:max_cases], _dedupe_rows(false_negatives)[:max_cases]


def _source_items(paths: list[Path]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for path in paths:
        payload = read_json(path)
        rows.extend(_annotated_rows(dict_rows(payload.get("items")), payload=payload, path=path))
    return _dedupe_rows(rows)


def _hard_miss_rows(hard_misses: dict[str, object], *, key: str, payload: dict[str, object], path: Path) -> list[dict[str, object]]:
    return _annotated_rows(dict_rows(hard_misses.get(key)), payload=payload, path=path)


def _annotated_rows(rows: list[dict[str, object]], *, payload: dict[str, object], path: Path) -> list[dict[str, object]]:
    citation = _payload_citation(payload)
    values: list[dict[str, object]] = []
    for row in rows:
        enriched = dict(row)
        _ = enriched.setdefault("source_citation", source_citation(row, citation))
        _ = enriched.setdefault("source_artifact", str(path))
        values.append(enriched)
    return values


def _payload_citation(payload: dict[str, object]) -> str:
    citations = payload.get("dataset_citations")
    for item in strings(citations):
        if item:
            return item
    return source_citation(payload)


def _is_low_confidence(row: dict[str, object]) -> bool:
    confidence = row.get("confidence")
    return bool(row.get("unknown")) or isinstance(confidence, int | float) and float(confidence) < 0.35


def _dedupe_rows(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    seen: set[str] = set()
    values: list[dict[str, object]] = []
    for row in rows:
        key = str(row.get("file_sha256") or row.get("fingerprint") or row.get("sha256") or row.get("path") or len(values))
        if key in seen:
            continue
        seen.add(key)
        values.append(row)
    return values
