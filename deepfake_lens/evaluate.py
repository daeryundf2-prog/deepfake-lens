from __future__ import annotations

import json
import shutil
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

from .calibration import calibration_readiness, score_distribution, threshold_operating_points
from .calibration import DEFAULT_THRESHOLD, quality_metrics, calibrate_threshold, load_calibration
from .calibration_contract import build_calibration_contract, calibration_file_metadata, calibration_status
from .calibration_v2 import (
    ConfidenceIntervalValue,
    bootstrap_confidence_intervals,
    build_calibration_operating_point,
    build_manual_review_policy,
    same_split_auto_threshold_blocked,
)
from .claims import build_claim_strength_for_evaluation
from .core import analyze_file
from .datasets import (
    ROBUSTNESS_TRANSFORMS,
    DatasetRecord,
    DatasetSummary,
    discover_dataset,
    is_negative_label,
    is_positive_label,
    load_dataset_manifest,
)
from .fusion import FusionProfile, apply_fusion_to_result
from .localization import score_heatmap_against_mask, summarize_localization
from .model_adapter import load_model_threshold
from .threshold_profile_w8 import build_threshold_profile


def evaluate_dataset(
    root: Path | str,
    *,
    pixel_mode: str = "off",
    pixel_max_side: int = 192,
    calibration_path: Path | None = None,
    model_path: Path | None = None,
    manifest_path: Path | None = None,
    fusion_profile: FusionProfile | None = None,
    localization: bool = False,
    heatmap_dir: Path | None = None,
    max_files: int | None = None,
    calibration_target_false_positive_rate: float = 0.05,
    auto_threshold: bool = False,
    split: str | None = None,
    threshold_override: int | None = None,
    threshold_source_override: str | None = None,
) -> dict[str, object]:
    root_path = Path(root)
    dataset_summary, records, split_filter = _dataset_records(
        root_path,
        manifest_path=manifest_path,
        max_files=max_files,
        split=split,
    )
    threshold, threshold_source = _threshold_info(calibration_path=calibration_path, model_path=model_path, fusion_profile=fusion_profile)
    if threshold_override is not None:
        threshold = max(0, min(101, int(round(float(threshold_override)))))
        threshold_source = threshold_source_override or "override"
    initial_threshold = threshold
    rows = []
    score_pairs: list[tuple[int, bool]] = []
    source_scores: dict[str, list[tuple[int, bool]]] = {}
    source_label_scores: dict[str, list[tuple[int, bool]]] = {}
    generator_scores: dict[str, list[tuple[int, bool]]] = {}

    for record in records:
        if record.label == "unknown":
            continue
        item = analyze_file(
            Path(record.path),
            root=root_path,
            pixel_mode=pixel_mode,
            pixel_max_side=pixel_max_side,
            model_path=model_path,
            heatmaps=localization,
            heatmap_dir=heatmap_dir,
            include_path_context=False,
        )
        if item.result and fusion_profile:
            item = replace(item, result=apply_fusion_to_result(item.result, fusion_profile))
        score = item.result.score if item.result else 0
        pixel_analysis = item.result.pixel_analysis if item.result else None
        model_analysis = item.result.model_analysis if item.result else None
        audio_analysis = item.result.audio_analysis if item.result else {}
        positive = is_positive_label(record.label)
        score_pairs.append((score, positive))
        source_scores.setdefault(record.source, []).append((score, positive))
        if record.source_label:
            source_label_scores.setdefault(record.source_label, []).append((score, positive))
        generator_key = _generator_key(record)
        if generator_key:
            generator_scores.setdefault(generator_key, []).append((score, positive))
        row = {
            "path": item.path,
            "label": record.label,
            "source": record.source,
            "generator": record.generator,
            "source_label": record.source_label,
            "source_family": record.source_family,
            "source_label_confidence": record.source_confidence,
            "split": record.split,
            "score": score,
            "predicted": "",
            "correct": False,
            "mask_path": record.mask_path,
            "width": record.width,
            "height": record.height,
            "source_guess": item.result.source_guess.label if item.result else "",
            "source_confidence": item.result.source_guess.confidence.value if item.result else "",
            "source_attribution_label": item.result.source_attribution_label if item.result else "",
            "content_class": item.result.content_class if item.result else "unknown",
            "pixel_score": pixel_analysis.score if pixel_analysis and pixel_analysis.available else None,
            "pixel_available": bool(pixel_analysis and pixel_analysis.available),
            "pixel_limitations": list(pixel_analysis.limitations) if pixel_analysis else [],
            "external_model_score": model_analysis.score if model_analysis and model_analysis.available else None,
            "external_model_available": bool(model_analysis and model_analysis.available),
            "external_model_name": model_analysis.model if model_analysis else "",
            "external_model_detail": model_analysis.detail if model_analysis else "",
            "external_model_limitations": list(model_analysis.limitations) if model_analysis else [],
            "audio_analysis": audio_analysis,
            "audio_evidence_class": str(audio_analysis.get("evidence_class") or "") if isinstance(audio_analysis, dict) else "",
            "audio_codec": audio_analysis.get("codec", {}) if isinstance(audio_analysis, dict) else {},
        }
        if item.result and item.result.pixel_analysis and item.result.pixel_analysis.heatmap_path:
            row["heatmap_path"] = item.result.pixel_analysis.heatmap_path
            row["tile_map"] = item.result.pixel_analysis.tile_map[:8]
        if localization and record.mask_path and item.result and item.result.pixel_analysis and item.result.pixel_analysis.heatmap_path:
            row["localization"] = score_heatmap_against_mask(item.result.pixel_analysis.heatmap_path, record.mask_path)
        rows.append(row)

    recommended_calibration = calibrate_threshold(score_pairs, target_false_positive_rate=calibration_target_false_positive_rate) if score_pairs else None
    auto_threshold_applied = False
    auto_threshold_blockers: list[str] = []
    if auto_threshold and recommended_calibration:
        positive_count = sum(1 for _, positive in score_pairs if positive)
        negative_count = sum(1 for _, positive in score_pairs if not positive)
        if same_split_auto_threshold_blocked(split_filter, auto_threshold=auto_threshold, calibration_path_loaded=calibration_path is not None):
            auto_threshold_blockers.append("auto_threshold_requires_distinct_calibration_split")
        elif positive_count == 0 or negative_count == 0:
            auto_threshold_blockers.append("auto_threshold_requires_positive_and_negative_reference_samples")
        elif recommended_calibration.threshold <= 0:
            auto_threshold_blockers.append("auto_threshold_recommended_non_positive_threshold")
        else:
            threshold = recommended_calibration.threshold
            threshold_source = "auto_calibration"
            auto_threshold_applied = True
    _apply_threshold_predictions(rows, threshold)
    metrics = quality_metrics(score_pairs, threshold)
    metrics_at_recommended_threshold = (
        quality_metrics(score_pairs, recommended_calibration.threshold)
        if recommended_calibration
        else {}
    )
    metrics_at_initial_threshold = quality_metrics(score_pairs, initial_threshold) if score_pairs else {}
    operating_points = threshold_operating_points(score_pairs) if score_pairs else []
    confidence_intervals: dict[str, ConfidenceIntervalValue] = bootstrap_confidence_intervals(score_pairs, threshold) if score_pairs else {"status": "no_scores"}
    calibration_operating_point = build_calibration_operating_point(
        initial_threshold=initial_threshold,
        active_threshold=threshold,
        target_false_positive_rate=calibration_target_false_positive_rate,
        threshold_source=threshold_source,
        split_filter=split_filter,
        auto_threshold=auto_threshold,
        auto_threshold_applied=auto_threshold_applied,
        auto_threshold_blockers=auto_threshold_blockers,
        threshold_operating_points=operating_points,
    )
    manual_review = build_manual_review_policy(confidence_intervals=confidence_intervals)
    distribution = score_distribution(score_pairs)
    readiness = (
        calibration_readiness(score_pairs, metrics_at_recommended_threshold or metrics)
        if score_pairs
        else {"status": "limited_calibration", "issues": ["no_scores"]}
    )
    recommended_payload = recommended_calibration.to_json() if recommended_calibration else {}
    recommended_contract = (
        build_calibration_contract(
            root=root_path,
            manifest_path=manifest_path,
            split_filter=split_filter,
            pixel_mode=pixel_mode,
            model_path=model_path,
            target_false_positive_rate=calibration_target_false_positive_rate,
            threshold=recommended_calibration.threshold,
            metrics=recommended_calibration.metrics,
            threshold_operating_points=operating_points,
        )
        if recommended_calibration
        else {}
    )
    recommended_status = (
        calibration_status(
            recommended_contract,
            expected_manifest_path=manifest_path,
            expected_split_filter=split_filter,
            expected_pixel_mode=pixel_mode,
            expected_model_path=model_path,
            expected_target_false_positive_rate=calibration_target_false_positive_rate,
        )
        if recommended_contract
        else {"status": "missing", "reasons": ["calibration_contract_missing"]}
    )
    if recommended_payload and recommended_contract:
        recommended_payload["calibration_contract"] = recommended_contract
        recommended_payload["calibration_status"] = recommended_status
    loaded_calibration = calibration_file_metadata(
        calibration_path,
        expected_manifest_path=manifest_path,
        expected_pixel_mode=pixel_mode,
        expected_model_path=model_path,
        expected_target_false_positive_rate=calibration_target_false_positive_rate,
    )
    active_contract = (
        loaded_calibration.get("calibration_contract", {})
        if calibration_path
        else recommended_contract
    )
    active_calibration_status = (
        loaded_calibration.get("calibration_status", {"status": "missing", "reasons": ["calibration_contract_missing"]})
        if calibration_path
        else recommended_status
    )
    pixel_coverage = _pixel_coverage(rows, pixel_mode=pixel_mode)
    external_model_coverage = _external_model_coverage(rows, model_path=model_path)
    runtime_environment = _runtime_environment(pixel_mode, pixel_coverage)
    confusion = _confusion(rows)
    case_summary = _case_summary(rows)
    per_source = {
        source: {
            **quality_metrics(pairs, threshold),
        }
        for source, pairs in source_scores.items()
    }
    per_source_label = {
        source_label: {
            **quality_metrics(pairs, threshold),
        }
        for source_label, pairs in source_label_scores.items()
    }
    per_generator_calibration = _per_generator_calibration(
        generator_scores,
        score_pairs,
        active_threshold=threshold,
        target_false_positive_rate=calibration_target_false_positive_rate,
    )
    payload: dict[str, object] = {
        "dataset": dataset_summary.to_json(),
        "manifest_path": str(manifest_path) if manifest_path else "",
        "split_filter": split_filter,
        "threshold": threshold,
        "threshold_source": threshold_source,
        "initial_threshold": initial_threshold,
        "calibration_path": str(calibration_path) if calibration_path else "",
        "calibration_contract": active_contract,
        "calibration_status": active_calibration_status,
        "auto_threshold": auto_threshold,
        "auto_threshold_applied": auto_threshold_applied,
        "auto_threshold_blockers": auto_threshold_blockers,
        "calibration_target_false_positive_rate": calibration_target_false_positive_rate,
        "metrics": metrics,
        "recommended_calibration": recommended_payload,
        "metrics_at_recommended_threshold": metrics_at_recommended_threshold,
        "metrics_at_initial_threshold": metrics_at_initial_threshold,
        "threshold_operating_points": operating_points,
        "confidence_intervals": confidence_intervals,
        "calibration_operating_point": calibration_operating_point,
        "manual_review": manual_review,
        "score_distribution": distribution,
        "calibration_readiness": readiness,
        "confusion": confusion,
        "case_summary": case_summary,
        "pixel_coverage": pixel_coverage,
        "external_model_coverage": external_model_coverage,
        "runtime_environment": runtime_environment,
        "runtime_warnings": _runtime_warnings(pixel_mode, pixel_coverage),
        "source_attribution": _source_attribution(rows),
        "localization": summarize_localization(rows),
        "per_source": per_source,
        "per_source_label": per_source_label,
        "per_generator_calibration": per_generator_calibration,
        "items": rows,
        "metric_notes": _metric_notes(),
    }
    payload["claim_strength"] = build_claim_strength_for_evaluation(payload)
    return payload


def calibrate_dataset(
    root: Path | str,
    *,
    pixel_mode: str = "off",
    pixel_max_side: int = 192,
    target_false_positive_rate: float = 0.05,
    max_files: int | None = None,
    model_path: Path | None = None,
    manifest_path: Path | None = None,
    split: str | None = None,
) -> dict[str, object]:
    score_pairs = _score_dataset(
        root,
        pixel_mode=pixel_mode,
        pixel_max_side=pixel_max_side,
        max_files=max_files,
        model_path=model_path,
        manifest_path=manifest_path,
        split=split,
    )
    profile = calibrate_threshold(score_pairs, target_false_positive_rate=target_false_positive_rate)
    split_filter = _split_filter(split)
    operating_points = threshold_operating_points(score_pairs)
    contract = build_calibration_contract(
        root=root,
        manifest_path=manifest_path,
        split_filter=split_filter,
        pixel_mode=pixel_mode,
        model_path=model_path,
        target_false_positive_rate=target_false_positive_rate,
        threshold=profile.threshold,
        metrics=profile.metrics,
        threshold_operating_points=operating_points,
    )
    payload = profile.to_json()
    payload["manifest_path"] = str(manifest_path) if manifest_path else ""
    payload["split_filter"] = split_filter
    payload["manifest_sha256"] = contract.get("manifest_sha256", "")
    payload["split_id"] = contract.get("split_id", "")
    payload["profile_id"] = contract.get("profile_id", "")
    payload["media"] = contract.get("media", "")
    payload["calibration_contract"] = contract
    payload["calibration_status"] = calibration_status(contract)
    payload["score_distribution"] = score_distribution(score_pairs)
    payload["threshold_operating_points"] = operating_points
    payload["calibration_readiness"] = calibration_readiness(score_pairs, profile.metrics)
    return payload


def build_calibration_report(
    root: Path | str,
    *,
    pixel_mode: str = "deep",
    pixel_max_side: int = 192,
    target_false_positive_rate: float = 0.05,
    model_path: Path | None = None,
    manifest_path: Path | None = None,
    max_files: int | None = None,
    split: str | None = None,
) -> dict[str, object]:
    calibration = calibrate_dataset(
        root,
        pixel_mode=pixel_mode,
        pixel_max_side=pixel_max_side,
        target_false_positive_rate=target_false_positive_rate,
        model_path=model_path,
        manifest_path=manifest_path,
        max_files=max_files,
        split=split,
    )
    evaluation = evaluate_dataset(
        root,
        pixel_mode=pixel_mode,
        pixel_max_side=pixel_max_side,
        model_path=model_path,
        manifest_path=manifest_path,
        max_files=max_files,
        calibration_target_false_positive_rate=target_false_positive_rate,
        auto_threshold=True,
        split=split,
    )
    return {
        "version": "calibration-report-v1",
        "root": str(Path(root)),
        "manifest_path": str(manifest_path) if manifest_path else "",
        "split_filter": _split_filter(split),
        "pixel_mode": pixel_mode,
        "model_path": str(model_path) if model_path else "",
        "target_false_positive_rate": target_false_positive_rate,
        "manifest_sha256": calibration.get("manifest_sha256", ""),
        "split_id": calibration.get("split_id", ""),
        "profile_id": calibration.get("profile_id", ""),
        "media": calibration.get("media", ""),
        "calibration_contract": calibration.get("calibration_contract", {}),
        "calibration_status": calibration.get("calibration_status", {}),
        "recommended_threshold": calibration.get("threshold"),
        "calibration_metrics": calibration.get("metrics", {}),
        "score_distribution": calibration.get("score_distribution", {}),
        "threshold_operating_points": calibration.get("threshold_operating_points", []),
        "calibration_readiness": calibration.get("calibration_readiness", {}),
        "evaluation_metrics": evaluation.get("metrics", {}),
        "evaluation_threshold": evaluation.get("threshold"),
        "evaluation_threshold_source": evaluation.get("threshold_source", ""),
        "default_threshold_metrics": evaluation.get("metrics_at_initial_threshold", {}),
        "metrics_at_initial_threshold": evaluation.get("metrics_at_initial_threshold", {}),
        "recommended_calibration": evaluation.get("recommended_calibration", {}),
        "metrics_at_recommended_threshold": evaluation.get("metrics_at_recommended_threshold", {}),
        "confidence_intervals": evaluation.get("confidence_intervals", {}),
        "calibration_operating_point": evaluation.get("calibration_operating_point", {}),
        "manual_review": evaluation.get("manual_review", {}),
        "pixel_coverage": evaluation.get("pixel_coverage", {}),
        "external_model_coverage": evaluation.get("external_model_coverage", {}),
        "runtime_environment": evaluation.get("runtime_environment", {}),
        "runtime_warnings": evaluation.get("runtime_warnings", []),
        "confusion": evaluation.get("confusion", {}),
        "per_source": evaluation.get("per_source", {}),
        "per_source_label": evaluation.get("per_source_label", {}),
        "per_generator_calibration": evaluation.get("per_generator_calibration", {}),
        "source_attribution": evaluation.get("source_attribution", {}),
        "case_summary": evaluation.get("case_summary", {}),
    }


def build_holdout_calibration_report(
    root: Path | str,
    *,
    pixel_mode: str = "deep",
    pixel_max_side: int = 192,
    target_false_positive_rate: float = 0.05,
    model_path: Path | None = None,
    manifest_path: Path | None = None,
    max_files: int | None = None,
    calibration_split: str = "val",
    test_split: str = "test",
) -> dict[str, object]:
    calibration = calibrate_dataset(
        root,
        pixel_mode=pixel_mode,
        pixel_max_side=pixel_max_side,
        target_false_positive_rate=target_false_positive_rate,
        max_files=max_files,
        model_path=model_path,
        manifest_path=manifest_path,
        split=calibration_split,
    )
    calibration_evaluation = evaluate_dataset(
        root,
        pixel_mode=pixel_mode,
        pixel_max_side=pixel_max_side,
        model_path=model_path,
        manifest_path=manifest_path,
        max_files=max_files,
        split=calibration_split,
        threshold_override=_int_value(calibration.get("threshold"), DEFAULT_THRESHOLD),
        threshold_source_override="holdout_calibration",
        calibration_target_false_positive_rate=target_false_positive_rate,
    )
    test_evaluation = evaluate_dataset(
        root,
        pixel_mode=pixel_mode,
        pixel_max_side=pixel_max_side,
        model_path=model_path,
        manifest_path=manifest_path,
        max_files=max_files,
        split=test_split,
        threshold_override=_int_value(calibration.get("threshold"), DEFAULT_THRESHOLD),
        threshold_source_override="holdout_calibration",
        calibration_target_false_positive_rate=target_false_positive_rate,
    )
    threshold_profile = build_threshold_profile(
        version="deepfake-lens-threshold-profile-w8-v1",
        modality=str(calibration.get("media") or "image"),
        claim_level="L3",
        threshold_source="holdout_calibration",
        target_fpr=target_false_positive_rate,
        target_recall=0.80,
        calibration_manifest_path=manifest_path,
        calibration_split_names=_split_filter(calibration_split),
        calibration_rows=_threshold_profile_rows(calibration_evaluation),
        test_split_names=_split_filter(test_split),
        test_rows=_threshold_profile_rows(test_evaluation),
        baseline_metrics=_numeric_metrics(test_evaluation.get("metrics_at_initial_threshold")),
    )
    payload = {
        "version": "holdout-calibration-report-v1",
        "status": "computed",
        "root": str(Path(root)),
        "manifest_path": str(manifest_path) if manifest_path else "",
        "pixel_mode": pixel_mode,
        "model_path": str(model_path) if model_path else "",
        "target_false_positive_rate": target_false_positive_rate,
        "threshold_source": "holdout_calibration",
        "manifest_sha256": calibration.get("manifest_sha256", ""),
        "split_id": calibration.get("split_id", ""),
        "profile_id": calibration.get("profile_id", ""),
        "media": calibration.get("media", ""),
        "calibration_contract": calibration.get("calibration_contract", {}),
        "calibration_status": calibration.get("calibration_status", {}),
        "calibration_split": _split_filter(calibration_split),
        "test_split": _split_filter(test_split),
        "source_split": threshold_profile.get("source_split", _split_filter(calibration_split)),
        "held_out_split": threshold_profile.get("held_out_split", _split_filter(test_split)),
        "confidence_intervals": test_evaluation.get("confidence_intervals", {}),
        "calibration": calibration,
        "test_evaluation": test_evaluation,
        "threshold_profile": threshold_profile,
        "quality_gate": _holdout_quality_gate(calibration, test_evaluation, target_false_positive_rate=target_false_positive_rate),
        "notes": [
            "Threshold is fit only on calibration_split and applied to test_split.",
            "A claimable gate is still limited to the listed dataset, split, and generator families.",
        ],
    }
    payload["claim_strength"] = build_claim_strength_for_evaluation(payload)
    return payload


def write_calibration_report(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def train_portable_baseline(
    root: Path | str,
    *,
    pixel_mode: str = "deep",
    pixel_max_side: int = 192,
    target_false_positive_rate: float = 0.05,
    max_files: int | None = None,
    manifest_path: Path | None = None,
    split: str | None = None,
) -> dict[str, object]:
    calibration = calibrate_dataset(
        root,
        pixel_mode=pixel_mode,
        pixel_max_side=pixel_max_side,
        target_false_positive_rate=target_false_positive_rate,
        max_files=max_files,
        manifest_path=manifest_path,
        split=split,
    )
    return {
        "type": "deepfake-lens-portable-threshold-v1",
        "name": "deepfake-lens portable pixel baseline",
        "threshold": calibration["threshold"],
        "target_false_positive_rate": target_false_positive_rate,
        "feature_source": "deepfake_lens_score",
        "pixel_mode": pixel_mode,
        "manifest_path": str(manifest_path) if manifest_path else "",
        "split_filter": _split_filter(split),
        "metrics": calibration.get("metrics", {}),
        "notes": [
            "This is a portable threshold baseline trained from local Deepfake Lens scores.",
            "It is not a neural checkpoint; use it as a calibration/model adapter until a verified pretrained model is added.",
        ],
    }


def evaluate_robustness_dataset(
    root: Path | str,
    *,
    pixel_mode: str = "deep",
    pixel_max_side: int = 192,
    calibration_path: Path | None = None,
    model_path: Path | None = None,
    manifest_path: Path | None = None,
    fusion_profile: FusionProfile | None = None,
    localization: bool = False,
    heatmap_dir: Path | None = None,
    max_files: int | None = None,
    calibration_target_false_positive_rate: float = 0.05,
    auto_threshold: bool = False,
    split: str | None = None,
) -> dict[str, object]:
    payload = evaluate_dataset(
        root,
        pixel_mode=pixel_mode,
        pixel_max_side=pixel_max_side,
        calibration_path=calibration_path,
        model_path=model_path,
        manifest_path=manifest_path,
        fusion_profile=fusion_profile,
        localization=localization,
        heatmap_dir=heatmap_dir,
        max_files=max_files,
        calibration_target_false_positive_rate=calibration_target_false_positive_rate,
        auto_threshold=auto_threshold,
        split=split,
    )
    transform_rows: dict[str, list[tuple[int, bool]]] = {}
    threshold = _int_value(payload.get("threshold"), DEFAULT_THRESHOLD)
    for row in _list_value(payload.get("items")):
        if not isinstance(row, dict):
            continue
        transform = _transform_for_path(str(row.get("path", "")))
        label = str(row.get("label", "unknown"))
        if transform is None or label == "unknown":
            continue
        transform_rows.setdefault(transform, []).append((_int_value(row.get("score"), 0), is_positive_label(label)))
    payload["robustness"] = {
        transform: quality_metrics(pairs, threshold)
        for transform, pairs in sorted(transform_rows.items())
    }
    payload["robustness_transforms"] = ROBUSTNESS_TRANSFORMS
    payload["claim_strength"] = build_claim_strength_for_evaluation(payload)
    return payload


def write_cases_jsonl(path: Path | str, rows: list[dict[str, object]]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_json_report(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _score_dataset(
    root: Path | str,
    *,
    pixel_mode: str,
    pixel_max_side: int,
    max_files: int | None,
    model_path: Path | None = None,
    manifest_path: Path | None = None,
    split: str | None = None,
) -> list[tuple[int, bool]]:
    root_path = Path(root)
    _, records, _ = _dataset_records(root_path, manifest_path=manifest_path, max_files=max_files, split=split)
    scores = []
    for record in records:
        if not (is_positive_label(record.label) or is_negative_label(record.label)):
            continue
        item = analyze_file(
            Path(record.path),
            root=root_path,
            pixel_mode=pixel_mode,
            pixel_max_side=pixel_max_side,
            model_path=model_path,
            include_path_context=False,
        )
        scores.append((item.result.score if item.result else 0, is_positive_label(record.label)))
    return scores


def _threshold_profile_rows(evaluation: Mapping[str, object]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for item in _list_value(evaluation.get("items")):
        if not isinstance(item, dict):
            continue
        label = str(item.get("label", "unknown"))
        if not (is_positive_label(label) or is_negative_label(label)):
            continue
        rows.append(
            {
                "score": _int_value(item.get("score"), 0),
                "label": is_positive_label(label),
                "split": str(item.get("split", "")),
                "artifact_hash": str(item.get("path", "")),
            }
        )
    return rows


def _numeric_metrics(value: object) -> dict[str, float | int | None]:
    if not isinstance(value, dict):
        return {}
    metrics: dict[str, float | int | None] = {}
    for key, item in value.items():
        if item is None or isinstance(item, int | float) and not isinstance(item, bool):
            metrics[str(key)] = item
    return metrics


def _dataset_records(
    root_path: Path,
    *,
    manifest_path: Path | None,
    max_files: int | None,
    split: str | None = None,
) -> tuple[DatasetSummary, list[DatasetRecord], list[str]]:
    if manifest_path:
        summary, records = load_dataset_manifest(manifest_path, root=root_path, max_files=max_files)
    else:
        summary, records = discover_dataset(root_path, max_files=max_files)
    split_filter = _split_filter(split)
    if split_filter:
        records = [record for record in records if str(record.split).lower() in split_filter]
        summary = _summary_records(root_path, records)
    return summary, records, split_filter


def _split_filter(split: str | None) -> list[str]:
    if split is None:
        return []
    filters: set[str] = set()
    for item in split.split(","):
        filters.update(_split_aliases(item))
    return sorted(filters)


def _split_aliases(value: str) -> set[str]:
    lowered = value.strip().lower()
    if not lowered:
        return set()
    if lowered in {"held-out", "heldout", "holdout", "held_out", "held-out-test"}:
        return {"held-out", "heldout", "holdout"}
    if lowered in {"calibration", "calibrate"}:
        return {"calibration"}
    if lowered in {"valid", "validation"}:
        return {"val", "valid", "validation"}
    if lowered in {"regression", "hard", "hard-example", "hard-examples"}:
        return {"regression"}
    return {lowered}


def _summary_records(root_path: Path, records: list[DatasetRecord]) -> DatasetSummary:
    splits: dict[str, int] = {}
    sources: dict[str, int] = {}
    source_labels: dict[str, int] = {}
    for record in records:
        splits[record.split] = splits.get(record.split, 0) + 1
        sources[record.source] = sources.get(record.source, 0) + 1
        if record.source_label:
            source_labels[record.source_label] = source_labels.get(record.source_label, 0) + 1
    return DatasetSummary(
        root=str(root_path),
        total=len(records),
        positive=sum(1 for record in records if is_positive_label(record.label)),
        negative=sum(1 for record in records if is_negative_label(record.label)),
        unknown=sum(1 for record in records if record.label == "unknown"),
        splits=splits,
        sources=sources,
        source_labels=source_labels,
    )


def _generator_key(record: DatasetRecord) -> str:
    for value in (record.generator, record.source_label, record.source):
        text = str(value or "").strip()
        if text and text not in {"unknown", "unknown-generator", "real", "ai", "unspecified"}:
            return text
    return ""


def _per_generator_calibration(
    generator_scores: dict[str, list[tuple[int, bool]]],
    score_pairs: list[tuple[int, bool]],
    *,
    active_threshold: int,
    target_false_positive_rate: float,
) -> dict[str, dict[str, object]]:
    negative_reference = [(score, positive) for score, positive in score_pairs if not positive]
    if not negative_reference:
        return {}
    rows: dict[str, dict[str, object]] = {}
    for generator, pairs in sorted(generator_scores.items()):
        positives = [(score, positive) for score, positive in pairs if positive]
        if not positives:
            continue
        calibration_pairs = [*positives, *negative_reference]
        recommended = calibrate_threshold(calibration_pairs, target_false_positive_rate=target_false_positive_rate)
        active_metrics = quality_metrics(calibration_pairs, active_threshold)
        recommended_metrics = quality_metrics(calibration_pairs, recommended.threshold)
        rows[generator] = {
            "positive_samples": len(positives),
            "negative_reference_samples": len(negative_reference),
            "active_threshold": active_threshold,
            "active_metrics": active_metrics,
            "recommended_threshold": recommended.threshold,
            "target_false_positive_rate": target_false_positive_rate,
            "metrics_at_recommended_threshold": recommended_metrics,
            "score_distribution": score_distribution(calibration_pairs),
            "calibration_readiness": calibration_readiness(calibration_pairs, recommended_metrics),
            "notes": [
                "Generator-specific thresholds compare this generator's positives against the shared negative reference set.",
                "Use as an operating-point hint, not as a release claim, unless the sample count and held-out split are sufficient.",
            ],
        }
    return rows


def _holdout_quality_gate(test_calibration: dict[str, object], test_evaluation: dict[str, object], *, target_false_positive_rate: float) -> dict[str, object]:
    metrics = _dict_value(test_evaluation.get("metrics"))
    calibration_readiness_payload = _dict_value(test_calibration.get("calibration_readiness"))
    issues = []
    if calibration_readiness_payload.get("status") != "claimable_calibration":
        issues.extend(str(item) for item in _list_value(calibration_readiness_payload.get("issues")) if isinstance(item, str))
    if _int_value(metrics.get("samples"), 0) < 20:
        issues.append("test_sample_count_below_20")
    if metrics.get("auroc") is None or _float_value(metrics.get("auroc")) < 0.70:
        issues.append("test_auroc_below_0_70")
    if metrics.get("average_precision") is None or _float_value(metrics.get("average_precision")) < 0.70:
        issues.append("test_average_precision_below_0_70")
    if _float_value(metrics.get("false_positive_rate")) > target_false_positive_rate:
        issues.append("test_false_positive_rate_above_target")
    if _float_value(metrics.get("recall")) < 0.50:
        issues.append("test_recall_below_0_50")
    return {
        "status": "claimable" if not issues else "smoke_only",
        "issues": issues,
    }


def _int_value(value: object, default: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return default
    try:
        return int(round(float(value)))
    except ValueError:
        return default


def _float_value(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _dict_value(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _list_value(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _threshold(*, calibration_path: Path | None, model_path: Path | None) -> int:
    return _threshold_info(calibration_path=calibration_path, model_path=model_path, fusion_profile=None)[0]


def _threshold_info(*, calibration_path: Path | None, model_path: Path | None, fusion_profile: FusionProfile | None) -> tuple[int, str]:
    if fusion_profile:
        return fusion_profile.threshold, "fusion_profile"
    calibration = load_calibration(calibration_path)
    if calibration:
        return calibration.threshold, "calibration"
    model_threshold = load_model_threshold(model_path)
    if model_threshold is not None:
        return model_threshold, "model_profile"
    return DEFAULT_THRESHOLD, "default"


def _apply_threshold_predictions(rows: list[dict[str, object]], threshold: int) -> None:
    for row in rows:
        label = str(row.get("label", "unknown"))
        if not (is_positive_label(label) or is_negative_label(label)):
            continue
        predicted_positive = _int_value(row.get("score"), 0) >= threshold
        positive = is_positive_label(label)
        row["predicted"] = "ai" if predicted_positive else "real"
        row["correct"] = predicted_positive == positive


def _confusion(rows: list[dict[str, object]]) -> dict[str, int]:
    confusion = {"true_positive": 0, "false_positive": 0, "true_negative": 0, "false_negative": 0}
    for row in rows:
        label = str(row.get("label", "unknown"))
        predicted = str(row.get("predicted", "unknown"))
        if is_positive_label(label) and predicted == "ai":
            confusion["true_positive"] += 1
        elif is_positive_label(label) and predicted != "ai":
            confusion["false_negative"] += 1
        elif is_negative_label(label) and predicted == "ai":
            confusion["false_positive"] += 1
        elif is_negative_label(label) and predicted != "ai":
            confusion["true_negative"] += 1
    return confusion


def _case_summary(rows: list[dict[str, object]]) -> dict[str, list[dict[str, object]]]:
    false_positives = [row for row in rows if is_negative_label(str(row.get("label", ""))) and row.get("predicted") == "ai"]
    false_negatives = [row for row in rows if is_positive_label(str(row.get("label", ""))) and row.get("predicted") != "ai"]
    return {
        "false_positives": sorted(false_positives, key=lambda row: _int_value(row.get("score"), 0), reverse=True),
        "false_negatives": sorted(false_negatives, key=lambda row: _int_value(row.get("score"), 0)),
    }


def _source_attribution(rows: list[dict[str, object]]) -> dict[str, object]:
    known = [row for row in rows if str(row.get("source", "")) not in {"", "unknown", "ai", "real", "unspecified"}]
    known_source_labels = [row for row in rows if str(row.get("source_label", "")) not in {"", "unknown-generator"}]
    guessed = [row for row in known if str(row.get("source_guess", "")) not in {"", "출처 단서 없음"}]
    high_confidence = [row for row in guessed if row.get("source_confidence") == "high"]
    source_counts: dict[str, int] = {}
    source_label_counts: dict[str, int] = {}
    for row in rows:
        source = str(row.get("source", "unknown"))
        source_counts[source] = source_counts.get(source, 0) + 1
        source_label = str(row.get("source_label", ""))
        if source_label:
            source_label_counts[source_label] = source_label_counts.get(source_label, 0) + 1
    return {
        "known_source_samples": len(known),
        "known_source_label_samples": len(known_source_labels),
        "with_source_guess": len(guessed),
        "high_confidence_source_guess": len(high_confidence),
        "unknown_source_rate": 1.0 - (len(guessed) / max(1, len(known))),
        "source_counts": dict(sorted(source_counts.items())),
        "source_label_counts": dict(sorted(source_label_counts.items())),
    }


def _pixel_coverage(rows: list[dict[str, object]], *, pixel_mode: str) -> dict[str, object]:
    image_rows = [row for row in rows if Path(str(row.get("path", ""))).suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}]
    available = sum(1 for row in image_rows if bool(row.get("pixel_available")))
    limitation_counts: dict[str, int] = {}
    for row in image_rows:
        limitations = row.get("pixel_limitations", [])
        if not isinstance(limitations, list):
            continue
        for limitation in limitations:
            text = str(limitation).strip()
            if text:
                limitation_counts[text] = limitation_counts.get(text, 0) + 1
    requested = pixel_mode != "off"
    return {
        "requested": requested,
        "mode": pixel_mode,
        "image_samples": len(image_rows),
        "available": available,
        "unavailable": max(0, len(image_rows) - available) if requested else 0,
        "coverage": available / max(1, len(image_rows)) if requested else 0.0,
        "limitation_counts": dict(sorted(limitation_counts.items())),
    }


def _external_model_coverage(rows: list[dict[str, object]], *, model_path: Path | None) -> dict[str, object]:
    requested = model_path is not None
    image_rows = [row for row in rows if Path(str(row.get("path", ""))).suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}]
    available = sum(1 for row in image_rows if bool(row.get("external_model_available")))
    limitation_counts: dict[str, int] = {}
    detail_counts: dict[str, int] = {}
    model_names: dict[str, int] = {}
    for row in image_rows:
        model_name = str(row.get("external_model_name", "")).strip()
        if model_name:
            model_names[model_name] = model_names.get(model_name, 0) + 1
        limitations = row.get("external_model_limitations", [])
        if isinstance(limitations, list):
            for limitation in limitations:
                text = str(limitation).strip()
                if text:
                    limitation_counts[text] = limitation_counts.get(text, 0) + 1
        detail = str(row.get("external_model_detail", "")).strip()
        if detail and not bool(row.get("external_model_available")):
            detail_counts[detail] = detail_counts.get(detail, 0) + 1
    return {
        "requested": requested,
        "model_path": str(model_path) if model_path else "",
        "image_samples": len(image_rows),
        "available": available if requested else 0,
        "unavailable": max(0, len(image_rows) - available) if requested else 0,
        "coverage": available / max(1, len(image_rows)) if requested else 0.0,
        "model_names": dict(sorted(model_names.items())),
        "limitation_counts": dict(sorted(limitation_counts.items())),
        "unavailable_detail_counts": dict(sorted(detail_counts.items())),
    }


def _runtime_warnings(pixel_mode: str, pixel_coverage: dict[str, object]) -> list[str]:
    if pixel_mode == "off":
        return []
    image_samples = _int_value(pixel_coverage.get("image_samples"), 0)
    available = _int_value(pixel_coverage.get("available"), 0)
    limitations = " ".join(str(key) for key in _dict_value(pixel_coverage.get("limitation_counts")))
    ffmpeg_fallback_used = "ffmpeg 폴백" in limitations or "ffmpeg fallback" in limitations
    warnings: list[str] = []
    if image_samples and available == 0:
        warnings.append("Pixel analysis was requested but no image sample produced available pixel evidence.")
    if image_samples and 0 < available < image_samples:
        warnings.append("Pixel analysis coverage is incomplete; avoid dataset-wide pixel-level claims until unsupported images are fixed.")
    if "Pillow" in limitations and not ffmpeg_fallback_used:
        warnings.append("JPEG/WebP pixel analysis needs optional Pillow support or an ffmpeg fallback decoder for those formats.")
    return warnings


def _runtime_environment(pixel_mode: str, pixel_coverage: dict[str, object]) -> dict[str, object]:
    pillow_available = _pillow_available()
    ffmpeg_available = _ffmpeg_available()
    if pixel_mode == "off":
        return {
            "pixel_mode": pixel_mode,
            "pillow_available": pillow_available,
            "ffmpeg_available": ffmpeg_available,
            "optional_image_dependency": "not_requested",
            "claim_readiness": "metadata_only",
            "notes": ["Pixel analysis was not requested; image claims are metadata/provenance/model-profile only."],
        }

    image_samples = _int_value(pixel_coverage.get("image_samples"), 0)
    available = _int_value(pixel_coverage.get("available"), 0)
    coverage = _float_value(pixel_coverage.get("coverage"))
    limitation_text = " ".join(str(key) for key in _dict_value(pixel_coverage.get("limitation_counts")))
    ffmpeg_fallback_used = "ffmpeg 폴백" in limitation_text or "ffmpeg fallback" in limitation_text
    notes: list[str] = []
    if not pillow_available and ffmpeg_fallback_used:
        notes.append("Pillow is not installed; ffmpeg fallback decoded non-PNG samples for pixel evidence.")
    elif not pillow_available:
        notes.append("Pillow is not installed; JPEG/WebP samples cannot contribute pixel evidence.")
    if image_samples == 0:
        claim_readiness = "no_image_samples"
        notes.append("No image samples were present in the evaluated rows.")
    elif available == 0:
        claim_readiness = "pixel_unavailable"
        notes.append("No evaluated image had usable pixel evidence.")
    elif coverage < 0.95:
        claim_readiness = "coverage_limited"
        notes.append("Pixel coverage is below 95%; report this as a limited smoke result.")
    else:
        claim_readiness = "pixel_claimable"
        notes.append("Pixel analysis covered at least 95% of image samples in this run.")
    return {
        "pixel_mode": pixel_mode,
        "pillow_available": pillow_available,
        "ffmpeg_available": ffmpeg_available,
        "optional_image_dependency": "available" if pillow_available else ("ffmpeg_fallback" if ffmpeg_fallback_used else "missing"),
        "claim_readiness": claim_readiness,
        "image_samples": image_samples,
        "pixel_available": available,
        "coverage": coverage,
        "pillow_related_limitations": "Pillow" in limitation_text,
        "notes": notes,
    }


def _pillow_available() -> bool:
    try:
        from PIL import Image as _Image  # type: ignore
    except ImportError:
        return False
    return _Image is not None


def _ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def _metric_notes() -> list[str]:
    return [
        "AUROC needs at least one positive and one negative sample.",
        "average_precision is PR AUC/AP over score ranking and is more sensitive to class imbalance.",
        "TPR@FPR reports best recall under fixed false-positive-rate ceilings.",
        "expected_calibration_error treats Deepfake Lens score/100 as a probability proxy; low ECE does not prove forensic truth.",
    ]


def _transform_for_path(path: str) -> str | None:
    parts = {part.lower() for part in Path(path).parts}
    for transform in ROBUSTNESS_TRANSFORMS:
        if transform in parts:
            return transform
    return None


def evaluate_image_detector_l4_gate(
    evaluation: Mapping[str, object],
    *,
    candidate_key: str = "",
) -> dict[str, object]:
    from .image_detector_candidate_claims import image_claim_evidence_boundaries

    raw_metrics = evaluation.get("metrics", evaluation)
    if not isinstance(raw_metrics, Mapping):
        raw_metrics = evaluation
    metrics = _numeric_metrics(raw_metrics)
    auroc = metrics.get("auroc")
    average_precision = metrics.get("average_precision")
    false_positive_rate = metrics.get("false_positive_rate")
    false_negative_rate = metrics.get("false_negative_rate")
    expected_calibration_error = metrics.get("expected_calibration_error")
    positive_count = _int_value(evaluation.get("positive_count") or metrics.get("positive_count"), 0)
    negative_count = _int_value(evaluation.get("negative_count") or metrics.get("negative_count"), 0)
    if positive_count == 0 or negative_count == 0:
        confusion = evaluation.get("confusion") or evaluation.get("confusion_matrix")
        if isinstance(confusion, Mapping):
            positive_count = _int_value(confusion.get("true_positive"), 0) + _int_value(confusion.get("false_negative"), 0)
            negative_count = _int_value(confusion.get("true_negative"), 0) + _int_value(confusion.get("false_positive"), 0)
    boundaries = image_claim_evidence_boundaries(
        positive_count,
        negative_count,
        auroc=auroc,
        average_precision=average_precision,
        false_positive_rate=false_positive_rate,
        false_negative_rate=false_negative_rate,
        expected_calibration_error=expected_calibration_error,
    )
    return {
        "version": "deepfake-lens-image-l4-gate-v1",
        "candidate_key": candidate_key,
        "positive_count": positive_count,
        "negative_count": negative_count,
        "auroc": auroc,
        "average_precision": average_precision,
        "false_positive_rate": false_positive_rate,
        "false_negative_rate": false_negative_rate,
        "expected_calibration_error": expected_calibration_error,
        "l3_status": boundaries["l3_status"],
        "l4_status": boundaries["l4_status"],
        "l3_blockers": boundaries["l3"]["blockers"],
        "l4_blockers": boundaries["l4"]["blockers"],
        "claim_level": boundaries["claim_level"],
        "metric_gates": {
            "min_auroc_l3": 0.75,
            "min_auroc_l4": 0.90,
            "min_average_precision_l3": 0.75,
            "min_average_precision_l4": 0.90,
            "max_false_positive_rate_l4": 0.05,
            "max_false_negative_rate_l4": 0.20,
            "max_expected_calibration_error_l4": 0.05,
        },
    }
