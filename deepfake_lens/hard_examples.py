from __future__ import annotations

import json
from pathlib import Path

from .hard_example_rows import (
    active_learning_rows,
    confusion_counts,
    current_index,
    current_status,
    dict_rows,
    eval_cases,
    fingerprint,
    float_value,
    int_value,
    manifest_rows,
    mapping,
    media_type,
    path_kw,
    prediction,
    read_json,
    recommendations,
    strings,
)
from .hard_example_metadata import failure_reason, source_citation, transform_history
from . import hard_regression


def build_hard_example_payload(
    *,
    eval_path: Path | str | None = None,
    source_eval_path: Path | str | None = None,
    current_eval_path: Path | str | None = None,
    current_source_eval_path: Path | str | None = None,
    train_manifest_path: Path | str | None = None,
    calibration_manifest_path: Path | str | None = None,
    heldout_manifest_path: Path | str | None = None,
    max_cases: int = 100,
    public_pack: bool = False,
    label_source: str = "",
    license_name: str = "",
    source_permission: str = "",
    media_type: str = "",
    detector_profile: str = "",
) -> dict[str, object]:
    eval_payload = read_json(eval_path) if eval_path else {}
    source_eval = read_json(source_eval_path) if source_eval_path else {}
    false_positives, false_negatives = eval_cases(eval_payload, max_cases=max_cases)
    source_items = dict_rows(source_eval.get("items"))
    confusions = [row for row in source_items if row.get("correct") is False]
    low_confidence = sorted(
        [row for row in source_items if float_value(row.get("confidence")) < 0.35 or bool(row.get("unknown"))],
        key=lambda row: float_value(row.get("confidence")),
    )
    counts = confusion_counts(confusions)
    active_rows = active_learning_rows(false_positives, false_negatives, confusions, low_confidence, max_cases=max_cases)
    manifest = _hard_example_manifest(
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
    regression = _regression_report(
        items,
        current_index(current_eval_path=current_eval_path, current_source_eval_path=current_source_eval_path),
        current_eval_provided=current_eval_path is not None or current_source_eval_path is not None,
    )
    split_leakage = _split_leakage(
        items,
        train_manifest_path=train_manifest_path,
        calibration_manifest_path=calibration_manifest_path,
        heldout_manifest_path=heldout_manifest_path,
    )
    public_pack_status = _public_pack_status(items, requested=public_pack)
    release_gate = hard_regression.hard_regression_release_gate(split_leakage, public_pack_status, regression, hard_regression_exclusions)
    regression_items = dict_rows(regression.get("items"))
    hard_regression_manifests = hard_regression.build_hard_regression_manifests(items)
    hard_regression_open_failures = hard_regression.hard_regression_open_count(regression)
    return {
        "version": "deepfake-lens-hard-example-report-v1",
        "inputs": {
            "eval_path": str(eval_path) if eval_path else "",
            "source_eval_path": str(source_eval_path) if source_eval_path else "",
            "current_eval_path": str(current_eval_path) if current_eval_path else "",
            "current_source_eval_path": str(current_source_eval_path) if current_source_eval_path else "",
        },
        "summary": {
            "false_positives": len(false_positives),
            "false_negatives": len(false_negatives),
            "source_confusions": len(confusions),
            "low_confidence_or_unknown": len(low_confidence),
            "managed_hard_examples": len(items),
            "regression_fixed": sum(1 for item in regression_items if item.get("current_status") == "fixed"),
            "split_leakage_status": split_leakage["status"],
            "public_pack_status": public_pack_status["status"],
            "release_gate_status": release_gate["status"],
            "hard_regression_open_failures": hard_regression_open_failures,
            "hard_regression_exclusions": len(hard_regression_exclusions),
        },
        "false_positives": false_positives[:max_cases],
        "false_negatives": false_negatives[:max_cases],
        "source_confusions": confusions[:max_cases],
        "low_confidence_or_unknown": low_confidence[:max_cases],
        "confusion_counts": counts,
        "active_learning_manifest": active_rows,
        "hard_example_manifest": manifest,
        "hard_regression_manifests": hard_regression_manifests,
        "hard_regression_exclusions": hard_regression_exclusions,
        "regression": regression,
        "split_leakage": split_leakage,
        "public_pack": public_pack_status,
        "release_gate": release_gate,
        "release_notes": _release_notes(items, regression_items),
        "recommendations": recommendations(counts, false_positives, false_negatives, low_confidence),
    }


def write_hard_example_payload(path: Path | str, **kwargs: object) -> dict[str, object]:
    payload = build_hard_example_payload(
        eval_path=path_kw(kwargs, "eval_path"),
        source_eval_path=path_kw(kwargs, "source_eval_path"),
        current_eval_path=path_kw(kwargs, "current_eval_path"),
        current_source_eval_path=path_kw(kwargs, "current_source_eval_path"),
        train_manifest_path=path_kw(kwargs, "train_manifest_path"),
        calibration_manifest_path=path_kw(kwargs, "calibration_manifest_path"),
        heldout_manifest_path=path_kw(kwargs, "heldout_manifest_path"),
        max_cases=int_value(kwargs.get("max_cases"), default=100),
        public_pack=bool(kwargs.get("public_pack")),
        label_source=str(kwargs.get("label_source", "")),
        license_name=str(kwargs.get("license_name", "")),
        source_permission=str(kwargs.get("source_permission", "")),
        media_type=str(kwargs.get("media_type", "")),
        detector_profile=str(kwargs.get("detector_profile", "")),
    )
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_hard_example_markdown_payload(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    summary = mapping(payload.get("summary"))
    lines = [
        "# Deepfake Lens Hard Examples",
        "",
        f"- False positives: {summary.get('false_positives', 0)}",
        f"- False negatives: {summary.get('false_negatives', 0)}",
        f"- Source confusions: {summary.get('source_confusions', 0)}",
        f"- Low confidence/unknown: {summary.get('low_confidence_or_unknown', 0)}",
        f"- Managed hard examples: {summary.get('managed_hard_examples', 0)}",
        "",
        "## Recommendations",
        "",
    ]
    lines.extend(f"- {item}" for item in strings(payload.get("recommendations")))
    lines.extend(["", "## Active Learning Rows", "", "| Priority | Reason | Path | Expected | Predicted |", "| --- | --- | --- | --- | --- |"])
    for row in dict_rows(payload.get("active_learning_manifest")):
        lines.append(f"| {row.get('priority', '')} | {row.get('reason', '')} | `{row.get('path', '')}` | {row.get('expected', '')} | {row.get('predicted', '')} |")
    output.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def build_hard_example_manifest(
    rows: list[dict[str, object]],
    *,
    label_source: str,
    license_name: str,
    source_permission: str,
    media_type_name: str,
    detector_profile: str,
) -> dict[str, object]:
    return _hard_example_manifest(
        rows,
        label_source=label_source,
        license_name=license_name,
        source_permission=source_permission,
        media_type_name=media_type_name,
        detector_profile=detector_profile,
    )


def build_hard_example_regression(
    items: list[dict[str, object]],
    current_rows: dict[str, dict[str, object]],
    *,
    current_eval_provided: bool,
) -> dict[str, object]:
    return _regression_report(items, current_rows, current_eval_provided=current_eval_provided)


def build_hard_example_split_leakage(
    items: list[dict[str, object]],
    *,
    train_manifest_path: Path | str | None,
    calibration_manifest_path: Path | str | None,
    heldout_manifest_path: Path | str | None,
) -> dict[str, object]:
    return _split_leakage(
        items,
        train_manifest_path=train_manifest_path,
        calibration_manifest_path=calibration_manifest_path,
        heldout_manifest_path=heldout_manifest_path,
    )


def build_hard_example_public_pack_status(items: list[dict[str, object]], *, requested: bool) -> dict[str, object]:
    return _public_pack_status(items, requested=requested)


def build_hard_example_release_notes(items: list[dict[str, object]], regression_rows: list[dict[str, object]]) -> dict[str, object]:
    return _release_notes(items, regression_rows)


def _hard_example_manifest(
    rows: list[dict[str, object]],
    *,
    label_source: str,
    license_name: str,
    source_permission: str,
    media_type_name: str,
    detector_profile: str,
) -> dict[str, object]:
    items = []
    for row in rows:
        row_license = license_name or str(row.get("license", row.get("license_name", "")))
        row_permission = source_permission or str(row.get("source_permission", row.get("permission", "")))
        failure_mode = str(row.get("reason", ""))
        item_media_type = media_type_name or media_type(str(row.get("path", "")))
        item = {
            "path": str(row.get("path", "")),
            "file_sha256": fingerprint(row),
            "label_source": label_source or str(row.get("label_source", row.get("source", ""))),
            "license": row_license,
            "source_permission": row_permission,
            "source_citation": source_citation(row),
            "failure_mode": failure_mode,
            "failure_class": str(row.get("failure_class", "")),
            "failure_reason": failure_reason(row, failure_mode),
            "media_type": item_media_type,
            "detector_profile": detector_profile or str(row.get("detector_profile", "default")),
            "split_assignment": "hard-regression",
            "public_pack_eligible": bool(row_license and row_permission),
            "expected": str(row.get("expected", "")),
            "predicted": str(row.get("predicted", "")),
            "score": row.get("score", row.get("confidence")),
            "source": str(row.get("source", "")),
            "generator": str(row.get("generator", "")),
            "priority": str(row.get("priority", "")),
            "transform_history": transform_history(row, item_media_type),
            "retest_command": _retest_command(row),
            "claim_downgrade": "review_only_not_claim_basis",
        }
        item["hard_class"] = hard_regression.hard_regression_class(item)
        items.append(item)
    return {"manifest_type": "hard-examples-regression-only", "split_policy": "separate from train/calibration/held-out claim manifests", "items": items}


def _regression_report(
    items: list[dict[str, object]],
    current_rows: dict[str, dict[str, object]],
    *,
    current_eval_provided: bool,
) -> dict[str, object]:
    rows = []
    for item in items:
        current = current_rows.get(str(item.get("file_sha256", ""))) or current_rows.get(str(item.get("path", "")))
        rows.append(_regression_row(item, current))
    return {"status": "evaluated" if current_eval_provided else "missing_current_eval", "items": rows}


def _regression_row(item: dict[str, object], current: dict[str, object] | None) -> dict[str, object]:
    if current is None:
        return {**_regression_base(item), "current_predicted": "", "current_score": None, "current_status": "missing_current"}
    current_predicted = prediction(current)
    return {
        **_regression_base(item),
        "current_predicted": current_predicted,
        "current_score": current.get("score", current.get("confidence")),
        "current_status": current_status(str(item.get("failure_mode", "")), current_predicted, current),
    }


def _regression_base(item: dict[str, object]) -> dict[str, object]:
    return {
        "path": item.get("path", ""),
        "fingerprint": item.get("file_sha256", ""),
        "hard_class": item.get("hard_class", ""),
        "failure_reason": item.get("failure_reason", ""),
        "source_citation": item.get("source_citation", ""),
        "transform_history": item.get("transform_history", []),
        "previous_failure_mode": item.get("failure_mode", ""),
        "previous_predicted": item.get("predicted", ""),
    }


def _split_leakage(
    items: list[dict[str, object]],
    *,
    train_manifest_path: Path | str | None,
    calibration_manifest_path: Path | str | None,
    heldout_manifest_path: Path | str | None,
) -> dict[str, object]:
    hard_hashes = {str(item.get("file_sha256", "")) for item in items if item.get("file_sha256")}
    hits = []
    for split_name, path in (("train", train_manifest_path), ("calibration", calibration_manifest_path), ("heldout", heldout_manifest_path)):
        for row in manifest_rows(path):
            row_fingerprint = fingerprint(row)
            if row_fingerprint in hard_hashes:
                hits.append({"split": split_name, "path": row.get("path", ""), "fingerprint": row_fingerprint})
    blockers = sorted({f"hard_example_hash_in_{hit['split']}_manifest" for hit in hits})
    return {"status": "blocked" if hits else "clear", "blockers": blockers, "items": hits}


def _public_pack_status(items: list[dict[str, object]], *, requested: bool) -> dict[str, object]:
    missing = [item for item in items if not item.get("license") or not item.get("source_permission")]
    blockers = ["missing_license_or_permission"] if requested and missing else []
    status = "rejected" if blockers else "accepted" if requested else "not_requested"
    return {"requested": requested, "status": status, "blockers": blockers, "eligible_items": len(items) - len(missing)}


def _retest_command(row: dict[str, object]) -> str:
    path = str(row.get("path", ""))
    target = path or "<reviewed-hard-example-path>"
    return f"python -m deepfake_lens scan {target} --split hard-regression --format json --json-out hard-regression-retest.json"


def _release_notes(items: list[dict[str, object]], regression_rows: list[dict[str, object]]) -> dict[str, object]:
    weak = sorted({str(item.get("generator") or item.get("source") or item.get("failure_mode")) for item in items if item.get("generator") or item.get("source") or item.get("failure_mode")})
    fixed = [row for row in regression_rows if row.get("current_status") == "fixed"]
    open_rows = [row for row in regression_rows if row.get("current_status") not in {"fixed"}]
    return {"known_weak_families": weak, "fixed_failures": fixed, "known_open_failures": open_rows, "claimability_note": "Hard examples are regression/review evidence only, not a held-out claim basis."}
