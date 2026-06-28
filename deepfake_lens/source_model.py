from __future__ import annotations

import json
import math
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict, Unpack

from .datasets import DatasetRecord, IMAGE_DATASET_EXTENSIONS, ROBUSTNESS_TRANSFORMS, discover_dataset, load_dataset_manifest
from .pixel import PixelRaster, _basic_stats, _edge_values, _load_raster, _luminance_values
from .source_evidence_contract import build_source_evidence_lanes, source_metric_contract
from .source_w7 import apply_w7_to_heldout_claim_gate, build_w7_source_attribution_gate


SOURCE_MODEL_TYPE = "deepfake-lens-source-centroid-v1"
SOURCE_FEATURE_VERSION = "local-distributional-forensics-v2"
DEFAULT_SOURCE_MAX_SIDE = 192
MAX_OPEN_SET_FALSE_ATTRIBUTION_RATE = 0.10
MIN_OPEN_SET_UNKNOWN_RECALL = 0.50
MIN_HELDOUT_SOURCE_SAMPLES = 10
MIN_HELDOUT_SOURCE_TOP1_ACCURACY = 0.50
MIN_HELDOUT_SOURCE_CLASSIFIED_RATE = 0.50
MAX_HELDOUT_SOURCE_CALIBRATION_ERROR = 0.20
MIN_SOURCE_ROBUSTNESS_TRANSFORMS = 2
MIN_SOURCE_ROBUSTNESS_SAMPLES = 20
MIN_SOURCE_ROBUSTNESS_TOP1_ACCURACY = 0.50


class _SourceWriteOptions(TypedDict, total=False):
    manifest_path: Path | str | None
    split: str | None


def _float_list(value: object) -> list[float]:
    if not isinstance(value, list):
        return []
    return [float(item) for item in value]


def _object_dict(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _string_items(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _profile_int(profile: dict[str, object], key: str, default: int) -> int:
    value = profile.get(key, default)
    if isinstance(value, bool):
        return default
    if isinstance(value, int | float | str):
        return int(value)
    return default


def _profile_float(profile: dict[str, object], key: str, default: float) -> float:
    value = profile.get(key, default)
    if isinstance(value, bool):
        return default
    if isinstance(value, int | float | str):
        return float(value)
    return default


def _row_confidence(row: dict[str, object]) -> float:
    return _profile_float(row, "confidence", 0.0)


@dataclass(frozen=True)
class SourceModelPrediction:
    available: bool
    source: str
    confidence: float
    ai_score: int
    source_scores: dict[str, float]
    raw_similarities: dict[str, float]
    top_matches: list[dict[str, object]]
    prototype_matches: list[dict[str, object]]
    unknown: bool
    detail: str
    limitations: list[str]


def train_source_attribution_model(
    root: Path | str,
    *,
    manifest_path: Path | str | None = None,
    max_side: int = DEFAULT_SOURCE_MAX_SIDE,
    min_class_count: int = 1,
    split: str | None = None,
) -> dict[str, object]:
    root_path = Path(root)
    summary, records = (
        load_dataset_manifest(manifest_path, root=root_path)
        if manifest_path
        else discover_dataset(root_path)
    )
    split_filter = _split_filter(split)
    records = _records_for_split(records, split_filter)
    training_record_count = len(records)
    vectors_by_label: dict[str, list[list[float]]] = {}
    paths_by_label: dict[str, list[str]] = {}
    family_by_label: dict[str, str] = {}
    skipped: list[dict[str, object]] = []
    for record in records:
        if Path(record.path).suffix.lower() not in IMAGE_DATASET_EXTENSIONS:
            continue
        if not record.source_label or record.source_label == "unknown-generator":
            skipped.append({"path": record.path, "reason": "missing source_label"})
            continue
        vector_payload = image_source_feature_vector(record.path, max_side=max_side)
        if not vector_payload["available"]:
            skipped.append({"path": record.path, "reason": "; ".join(_string_items(vector_payload.get("limitations")))})
            continue
        vectors_by_label.setdefault(record.source_label, []).append(_float_list(vector_payload.get("vector")))
        paths_by_label.setdefault(record.source_label, []).append(record.path)
        family_by_label.setdefault(record.source_label, record.source_family or "unknown")

    classes: dict[str, object] = {}
    training_vectors: list[tuple[str, list[float]]] = []
    for label, vectors in sorted(vectors_by_label.items()):
        if len(vectors) < min_class_count:
            skipped.append({"source_label": label, "reason": f"class has fewer than {min_class_count} image records"})
            continue
        centroid = _normalize_vector(_mean_vector(vectors))
        classes[label] = {
            "count": len(vectors),
            "source_family": family_by_label.get(label, "unknown"),
            "centroid": centroid,
            "prototypes": _prototype_payloads(label, vectors, paths_by_label.get(label, [])),
        }
        for vector in vectors:
            training_vectors.append((label, vector))

    calibration = _calibrate_thresholds(classes, training_vectors)
    image_source_labels = {label: len(vectors) for label, vectors in sorted(vectors_by_label.items())}
    ai_labels = sorted(label for label in classes if label != "real-camera")
    ready = "real-camera" in classes and len(ai_labels) >= 2
    ready_blockers = _source_ready_blockers(classes, image_source_labels, min_class_count=min_class_count)
    return {
        "type": SOURCE_MODEL_TYPE,
        "name": "Deepfake Lens low-bit residual source attribution baseline",
        "feature_version": SOURCE_FEATURE_VERSION,
        "root": str(root_path),
        "manifest_path": str(manifest_path) if manifest_path else "",
        "training_scope": {
            "split_filter": split_filter,
            "records": training_record_count,
            "manifest_path": str(manifest_path) if manifest_path else "",
            "root": str(root_path),
        },
        "max_side": max_side,
        "min_class_count": min_class_count,
        "summary": summary.to_json(),
        "image_source_label_counts": image_source_labels,
        "classes": classes,
        "class_count": len(classes),
        "ready": ready,
        "ready_blockers": ready_blockers,
        "calibration": calibration,
        "reject_policy": {
            "closed_set": True,
            "unknown_when": [
                "top similarity is below calibration.min_similarity",
                "top-vs-runner-up margin is below calibration.min_margin",
            ],
            "min_similarity": calibration.get("min_similarity", 0.0),
            "min_margin": calibration.get("min_margin", 0.0),
        },
        "privacy": {
            "prototype_paths": "redacted",
            "prototype_path_hash": "sha256(path) first 16 hex chars",
            "notes": "Prototype evidence exposes nearest examples without raw local paths.",
        },
        "real_label": "real-camera",
        "limitations": [
            "This is a local pixel-feature centroid baseline, not a calibrated forensic neural model.",
            "It is closed-set: labels absent from the manifest should be rejected as unknown, not forced into a known generator.",
            "Post-processing, screenshots, resizing, recompression, and editing can erase or alter source traces.",
        ],
        "skipped": skipped[:200],
    }


def write_source_attribution_model(
    root: Path | str,
    output_path: Path | str,
    *,
    manifest_path: Path | str | None = None,
    max_side: int = DEFAULT_SOURCE_MAX_SIDE,
    min_class_count: int = 1,
    split: str | None = None,
) -> dict[str, object]:
    payload = train_source_attribution_model(
        root,
        manifest_path=manifest_path,
        max_side=max_side,
        min_class_count=min_class_count,
        split=split,
    )
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def evaluate_source_attribution_model(
    root: Path | str,
    model_path: Path | str,
    *,
    manifest_path: Path | str | None = None,
    holdout_manifest_path: Path | str | None = None,
    split: str | None = None,
) -> dict[str, object]:
    root_path = Path(root)
    profile = load_source_attribution_model(model_path)
    evaluation_manifest_path = holdout_manifest_path or manifest_path
    _, records = (
        load_dataset_manifest(evaluation_manifest_path, root=root_path)
        if evaluation_manifest_path
        else discover_dataset(root_path)
    )
    split_filter = _split_filter(split)
    records = _records_for_split(records, split_filter)
    rows: list[dict[str, object]] = []
    confusion: dict[str, dict[str, int]] = {}
    per_source: dict[str, dict[str, int]] = {}
    classes = _object_dict(profile.get("classes"))
    known_sources = sorted(str(label) for label in classes)
    top1 = 0
    top3 = 0
    known = 0
    rejected = 0
    for record in records:
        if Path(record.path).suffix.lower() not in IMAGE_DATASET_EXTENSIONS:
            continue
        expected = record.source_label
        if not expected or expected == "unknown-generator":
            continue
        prediction = predict_source_attribution(profile, record.path)
        predicted = prediction.source if prediction.available else "unavailable"
        known += 1
        if prediction.unknown:
            rejected += 1
        if predicted == expected:
            top1 += 1
        expected_in_top3 = any(match.get("source") == expected for match in prediction.top_matches[:3])
        if expected_in_top3:
            top3 += 1
        source_metrics = per_source.setdefault(expected, {"samples": 0, "top1": 0, "top3": 0, "rejected": 0})
        source_metrics["samples"] += 1
        source_metrics["top1"] += int(predicted == expected)
        source_metrics["top3"] += int(expected_in_top3)
        source_metrics["rejected"] += int(prediction.unknown)
        confusion.setdefault(expected, {})
        confusion[expected][predicted] = confusion[expected].get(predicted, 0) + 1
        rows.append(
            {
                "path": record.path,
                "expected": expected,
                "predicted": predicted,
                "correct": predicted == expected,
                "confidence": prediction.confidence,
                "unknown": prediction.unknown,
                "open_set_expected": expected not in known_sources,
                "source_decision": _source_decision(prediction),
                "claim_wording": _source_claim_wording(prediction),
                "evidence_basis": _source_evidence_basis(prediction),
                "caveat": _source_caveat(),
                "top_candidates": _source_candidate_rows(prediction),
                "top_matches": prediction.top_matches[:5],
                "prototype_matches": prediction.prototype_matches[:5],
                "detail": prediction.detail,
            }
        )
    calibration = _object_dict(profile.get("calibration"))
    evaluation_scope = _evaluation_scope(
        profile,
        root_path,
        manifest_path=evaluation_manifest_path,
        split_filter=split_filter,
        holdout_manifest_path=holdout_manifest_path,
    )
    open_set = _open_set_metrics(rows, known_sources)
    open_set_gate = _open_set_gate(open_set)
    calibration_metrics = _source_calibration_metrics(rows)
    abstention_gate = _abstention_gate(calibration_metrics, open_set_gate)
    metrics = {
        "top1_accuracy": top1 / max(1, known),
        "top3_accuracy": top3 / max(1, known),
        "unknown_reject_rate": rejected / max(1, known),
        "classified_rate": (known - rejected) / max(1, known),
        "open_set_unknown_precision": open_set["unknown_precision"],
        "open_set_unknown_recall": open_set["unknown_recall"],
        "open_set_false_attribution_rate": open_set["false_attribution_rate"],
        "source_expected_calibration_error": calibration_metrics["expected_calibration_error"],
        "source_brier_score": calibration_metrics["brier_score"],
        "mean_confidence": sum(_profile_float(row, "confidence", 0.0) for row in rows) / max(1, known),
        "macro_top1_accuracy": sum(values["top1"] / max(1, values["samples"]) for values in per_source.values()) / max(1, len(per_source)),
        "macro_top3_accuracy": sum(values["top3"] / max(1, values["samples"]) for values in per_source.values()) / max(1, len(per_source)),
    }
    metrics.update(source_metric_contract(metrics, calibration_metrics, confusion))
    unknown_source_behavior = _unknown_source_behavior(open_set)
    heldout_claim_gate = _heldout_source_claim_gate(
        profile,
        evaluation_scope=evaluation_scope,
        samples=known,
        metrics=metrics,
        open_set_gate=open_set_gate,
        calibration_metrics=calibration_metrics,
        source_robustness={},
    )
    w7_source_attribution_gate = build_w7_source_attribution_gate(
        {
            "metrics": metrics,
            "per_source": per_source,
            "known_sources": known_sources,
            "open_set": open_set,
            "open_set_gate": open_set_gate,
        }
    )
    heldout_claim_gate = apply_w7_to_heldout_claim_gate(heldout_claim_gate, w7_source_attribution_gate)
    _apply_source_claim_gate(rows, heldout_claim_gate)
    return {
        "version": "source-attribution-eval-v1",
        "model_path": str(model_path),
        "manifest_path": str(evaluation_manifest_path) if evaluation_manifest_path else "",
        "holdout_manifest_path": str(holdout_manifest_path) if holdout_manifest_path else "",
        "ready": bool(profile.get("ready", False)),
        "ready_blockers": _string_items(profile.get("ready_blockers")),
        "evaluation_scope": evaluation_scope,
        "samples": known,
        "known_sources": known_sources,
        "open_set_classes": _open_set_class_declaration(open_set),
        "source_evaluation_record": _source_evaluation_record(
            metrics=metrics,
            calibration_metrics=calibration_metrics,
            open_set=open_set,
            open_set_gate=open_set_gate,
            abstention_gate=abstention_gate,
        ),
        "open_set": open_set,
        "open_set_gate": open_set_gate,
        "unknown_source_behavior": unknown_source_behavior,
        "calibration_metrics": calibration_metrics,
        "source_thresholds": _source_thresholds(calibration),
        "abstention_gate": abstention_gate,
        "robustness_transforms": {
            "declared": list(ROBUSTNESS_TRANSFORMS),
            "report_required_for_source_attribution": True,
            "report": _source_robustness_transform_report({}),
        },
        "w7_source_attribution_gate": w7_source_attribution_gate,
        "heldout_claim_gate": heldout_claim_gate,
        "source_evidence_lanes": build_source_evidence_lanes(metrics, open_set_gate, heldout_claim_gate),
        "source_claim_policy": _source_claim_policy(profile, known_sources, open_set_gate, heldout_claim_gate),
        "metrics": metrics,
        "per_source": {
            label: {
                **values,
                "top1_accuracy": values["top1"] / max(1, values["samples"]),
                "top3_accuracy": values["top3"] / max(1, values["samples"]),
                "unknown_reject_rate": values["rejected"] / max(1, values["samples"]),
            }
            for label, values in sorted(per_source.items())
        },
        "confusion": {label: dict(sorted(values.items())) for label, values in sorted(confusion.items())},
        "items": rows,
        "reject_policy": {
            "closed_set": True,
            "abstention_gate": abstention_gate,
            "unknown_when": [
                "top similarity is below calibration.min_similarity",
                "top-vs-runner-up margin is below calibration.min_margin",
            ],
            "min_similarity": _profile_float(calibration, "min_similarity", 0.0),
            "min_margin": _profile_float(calibration, "min_margin", 0.0),
        },
        "limitations": _string_items(profile.get("limitations")),
    }


def _source_evaluation_record(
    *,
    metrics: dict[str, object],
    calibration_metrics: dict[str, object],
    open_set: dict[str, object],
    open_set_gate: dict[str, object],
    abstention_gate: dict[str, object],
) -> dict[str, object]:
    return {
        "version": "source-evaluation-record-v1",
        "top1_accuracy": metrics.get("top1_accuracy"),
        "top3_accuracy": metrics.get("top3_accuracy"),
        "macro_f1": metrics.get("macro_f1"),
        "unknown_recall": metrics.get("open_set_unknown_recall"),
        "false_attribution_rate": metrics.get("open_set_false_attribution_rate"),
        "calibration": {
            "expected_calibration_error": calibration_metrics.get("expected_calibration_error"),
            "brier_score": calibration_metrics.get("brier_score"),
            "reliability_bins": calibration_metrics.get("reliability_bins", []),
        },
        "abstention_coverage": abstention_gate.get("coverage"),
        "abstention_gate": abstention_gate,
        "known_classes": _string_items(open_set.get("known_sources")),
        "unknown_open_set_classes": _string_items(open_set.get("unseen_source_labels")),
        "open_set_gate": open_set_gate,
    }


def _open_set_class_declaration(open_set: dict[str, object]) -> dict[str, object]:
    return {
        "known": _string_items(open_set.get("known_sources")),
        "unknown_open_set": _string_items(open_set.get("unseen_source_labels")),
        "policy": "classes absent from the trained source model are evaluated as unknown/open-set and must not be forced into known labels",
    }


def _abstention_gate(calibration_metrics: dict[str, object], open_set_gate: dict[str, object]) -> dict[str, object]:
    curve = calibration_metrics.get("abstention_curve")
    rows = [row for row in curve if isinstance(row, dict)] if isinstance(curve, list) else []
    selected = _selected_abstention_row(rows)
    confidence_threshold = _profile_float(selected, "confidence_threshold", 0.0)
    return {
        "version": "source-abstention-gate-v1",
        "passed": bool(open_set_gate.get("passed", False)),
        "confidence_threshold": confidence_threshold,
        "coverage": _profile_float(selected, "coverage", 0.0),
        "accepted": _profile_int(selected, "accepted", 0),
        "abstained": _profile_int(selected, "abstained", 0),
        "thresholds": {
            "min_similarity": "calibration.min_similarity or per-source calibration.min_similarity",
            "min_margin": "calibration.min_margin or per-source calibration.min_margin",
            "confidence_threshold": confidence_threshold,
        },
        "coverage_curve": rows,
        "unknown_rejection_gate": open_set_gate,
    }


def _selected_abstention_row(rows: list[dict[str, object]]) -> dict[str, object]:
    if not rows:
        return {}
    for row in rows:
        if _profile_float(row, "confidence_threshold", 0.0) >= 0.8:
            return row
    return rows[-1]


def _source_decision(prediction: SourceModelPrediction) -> str:
    if not prediction.available:
        return "insufficient_evidence"
    if prediction.unknown or prediction.source == "unknown":
        return "unknown_open_set"
    return "known_source_candidate"


def _source_claim_wording(prediction: SourceModelPrediction) -> str:
    decision = _source_decision(prediction)
    if decision == "known_source_candidate":
        return f"Source model estimate: {prediction.source}. This is not a factual generator claim."
    if decision == "unknown_open_set":
        return "Unknown/open-set source: the model did not name a known generator."
    return "Insufficient source evidence: no generator should be named."


def _source_evidence_basis(prediction: SourceModelPrediction) -> list[str]:
    if not prediction.available:
        return ["source attribution model unavailable or unusable for this media"]
    return [
        "local source centroid similarity",
        "per-source source-attribution thresholds",
        "top-vs-runner-up margin",
        "open-set rejection policy",
    ]


def _source_caveat() -> str:
    return "Generator naming is a source-attribution model estimate, not a factual generator claim from pixels alone."


def _source_candidate_rows(prediction: SourceModelPrediction) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for match in prediction.top_matches[:5]:
        source = str(match.get("source", ""))
        rows.append(
            {
                "source": source,
                "score": _profile_float(match, "probability", 0.0),
                "similarity": _profile_float(match, "similarity", 0.0),
                "threshold": _candidate_threshold(match),
                "evidence_basis": "local source centroid similarity compared with per-source reject thresholds",
                "caveat": _source_caveat(),
            }
        )
    return rows


def _candidate_threshold(match: dict[str, object]) -> dict[str, object]:
    threshold = _object_dict(match.get("source_threshold"))
    return _threshold_payload(threshold)


def _threshold_payload(threshold: dict[str, object]) -> dict[str, object]:
    return {
        "min_similarity": _profile_float(threshold, "min_similarity", 0.0),
        "min_margin": _profile_float(threshold, "min_margin", 0.0),
        "training_samples": _profile_int(threshold, "training_samples", 0),
    }


def _source_thresholds(calibration: dict[str, object]) -> dict[str, object]:
    per_source = _object_dict(calibration.get("per_source"))
    return {
        "version": "source-thresholds-v1",
        "separate_from_real_fake_threshold": True,
        "global": {
            "min_similarity": _profile_float(calibration, "min_similarity", 0.0),
            "min_margin": _profile_float(calibration, "min_margin", 0.0),
        },
        "per_source": {
            str(label): _threshold_payload(_object_dict(value))
            for label, value in sorted(per_source.items())
            if isinstance(value, dict)
        },
        "notes": [
            "Source thresholds are calibrated separately from real/fake detection thresholds.",
            "A source threshold only governs whether a generator family can be named as a model estimate.",
        ],
    }


def _open_set_gate(open_set: dict[str, object]) -> dict[str, object]:
    blockers: list[str] = []
    unseen_samples = _profile_int(open_set, "unseen_samples", 0)
    false_attribution_rate = _profile_float(open_set, "false_attribution_rate", 1.0)
    unknown_recall = _profile_float(open_set, "unknown_recall", 0.0)
    if unseen_samples <= 0:
        blockers.append("open_set_unseen_samples_missing")
    if false_attribution_rate > MAX_OPEN_SET_FALSE_ATTRIBUTION_RATE:
        blockers.append("open_set_false_attribution_rate_too_high")
    if unseen_samples > 0 and unknown_recall < MIN_OPEN_SET_UNKNOWN_RECALL:
        blockers.append("open_set_unknown_recall_too_low")
    return {
        "version": "source-open-set-gate-v1",
        "passed": not blockers,
        "blockers": blockers,
        "thresholds": {
            "max_false_attribution_rate": MAX_OPEN_SET_FALSE_ATTRIBUTION_RATE,
            "min_unknown_recall": MIN_OPEN_SET_UNKNOWN_RECALL,
        },
        "observed": {
            "unseen_samples": unseen_samples,
            "false_attribution_rate": false_attribution_rate,
            "unknown_recall": unknown_recall,
        },
    }


def _source_claim_policy(
    profile: dict[str, object],
    known_sources: list[str],
    open_set_gate: dict[str, object],
    heldout_claim_gate: dict[str, object],
) -> dict[str, object]:
    real_label = str(profile.get("real_label") or "real-camera")
    ai_sources = [source for source in known_sources if source != real_label]
    blockers = [str(item) for item in _string_items(profile.get("ready_blockers"))]
    if real_label not in known_sources:
        blockers.append("real_control_source_missing")
    if len(ai_sources) < 2:
        blockers.append("neighbor_generator_controls_missing")
    blockers.extend(_string_items(open_set_gate.get("blockers")))
    blockers.extend(_string_items(heldout_claim_gate.get("blockers")))
    return {
        "version": "source-claim-policy-v1",
        "allowed": bool(heldout_claim_gate.get("source_attribution_allowed", False)),
        "claim_ceiling": str(heldout_claim_gate.get("max_allowed_claim", "source_hint")),
        "claim_type": "source_attribution_model_estimate",
        "wording": "Name a generator only as a calibrated model estimate, never as a factual claim from pixels alone.",
        "blockers": _dedupe_strings(blockers),
        "requires": [
            "held-out source-eval split or manifest",
            "neighboring generator families",
            "real-camera controls",
            "unknown/open-set generator samples",
            "open-set false-attribution gate",
            "source robustness transform report",
            "ready model/data card before release wording",
        ],
        "decision_labels": {
            "known_source_candidate": "candidate generator family estimate",
            "unknown_open_set": "unknown or unseen generator; no known generator named",
            "insufficient_evidence": "source model unavailable or below evidence threshold",
        },
    }


def _unknown_source_behavior(open_set: dict[str, object]) -> dict[str, object]:
    return {
        "version": "source-unknown-behavior-v1",
        "known_sources": _string_items(open_set.get("known_sources")),
        "unseen_source_labels": _string_items(open_set.get("unseen_source_labels")),
        "known_samples": _profile_int(open_set, "known_samples", 0),
        "unseen_samples": _profile_int(open_set, "unseen_samples", 0),
        "unknown_predictions": _profile_int(open_set, "unknown_predictions", 0),
        "unseen_unknown_predictions": _profile_int(open_set, "unseen_unknown_predictions", 0),
        "known_unknown_predictions": _profile_int(open_set, "known_unknown_predictions", 0),
        "unknown_precision": _profile_float(open_set, "unknown_precision", 0.0),
        "unknown_recall": _profile_float(open_set, "unknown_recall", 0.0),
        "false_attribution_rate": _profile_float(open_set, "false_attribution_rate", 1.0),
        "known_reject_rate": _profile_float(open_set, "known_reject_rate", 0.0),
        "notes": _string_items(open_set.get("notes")),
    }


def _heldout_source_claim_gate(
    profile: dict[str, object],
    *,
    evaluation_scope: dict[str, object],
    samples: int,
    metrics: dict[str, object],
    open_set_gate: dict[str, object],
    calibration_metrics: dict[str, object],
    source_robustness: dict[str, object],
) -> dict[str, object]:
    blockers: list[str] = []
    if not bool(profile.get("ready", False)):
        blockers.append("source_model_ready_false")
    blockers.extend(_string_items(profile.get("ready_blockers")))
    if bool(evaluation_scope.get("resubstitution", True)):
        blockers.append("source_eval_resubstitution")
    if samples < MIN_HELDOUT_SOURCE_SAMPLES:
        blockers.append(f"source_eval_samples_below_{MIN_HELDOUT_SOURCE_SAMPLES}")
    top1 = _optional_metric(metrics, "top1_accuracy")
    if top1 is None:
        blockers.append("source_eval_top1_accuracy_missing")
    elif top1 < MIN_HELDOUT_SOURCE_TOP1_ACCURACY:
        blockers.append(f"source_eval_top1_accuracy_below_{MIN_HELDOUT_SOURCE_TOP1_ACCURACY:.2f}")
    classified_rate = _optional_metric(metrics, "classified_rate")
    if classified_rate is None:
        blockers.append("source_eval_classified_rate_missing")
    elif classified_rate < MIN_HELDOUT_SOURCE_CLASSIFIED_RATE:
        blockers.append(f"source_eval_classified_rate_below_{MIN_HELDOUT_SOURCE_CLASSIFIED_RATE:.2f}")
    blockers.extend(_string_items(open_set_gate.get("blockers")))
    calibration_error = _optional_metric(calibration_metrics, "expected_calibration_error")
    if calibration_error is None:
        blockers.append("source_eval_expected_calibration_error_missing")
    elif calibration_error > MAX_HELDOUT_SOURCE_CALIBRATION_ERROR:
        blockers.append(f"source_eval_expected_calibration_error_above_{MAX_HELDOUT_SOURCE_CALIBRATION_ERROR:.2f}")
    robustness = _source_robustness_transform_report(source_robustness)
    if not bool(robustness.get("passed", False)):
        blockers.extend(_string_items(robustness.get("blockers")))
    deduped = _dedupe_strings(blockers)
    allowed = not deduped
    return {
        "version": "source-attribution-heldout-claim-gate-v1",
        "source_attribution_allowed": allowed,
        "max_allowed_claim": "source_attribution" if allowed else "source_hint",
        "claim_wording": "source attribution model estimate" if allowed else "source hint",
        "blockers": deduped,
        "required_evidence": [
            "ready source model with at least two AI classes and real-camera",
            "non-overlapping held-out source-eval",
            "open-set unknown source rows",
            "calibration metrics",
            "robustness transform report",
            "ready model/data card before release wording",
        ],
        "observed_metrics": {
            "samples": samples,
            "top1_accuracy": top1,
            "top3_accuracy": _optional_metric(metrics, "top3_accuracy"),
            "unknown_reject_rate": _optional_metric(metrics, "unknown_reject_rate"),
            "classified_rate": classified_rate,
            "open_set_unknown_recall": _optional_metric(metrics, "open_set_unknown_recall"),
            "open_set_false_attribution_rate": _optional_metric(metrics, "open_set_false_attribution_rate"),
            "macro_f1": _optional_metric(metrics, "macro_f1"),
            "false_attribution_rate": _optional_metric(metrics, "false_attribution_rate"),
            "unknown_false_accept_rate": _optional_metric(metrics, "unknown_false_accept_rate"),
            "expected_calibration_error": calibration_error,
            "source_brier_score": _optional_metric(calibration_metrics, "brier_score"),
        },
        "thresholds": {
            "min_samples": MIN_HELDOUT_SOURCE_SAMPLES,
            "min_top1_accuracy": MIN_HELDOUT_SOURCE_TOP1_ACCURACY,
            "min_classified_rate": MIN_HELDOUT_SOURCE_CLASSIFIED_RATE,
            "max_open_set_false_attribution_rate": MAX_OPEN_SET_FALSE_ATTRIBUTION_RATE,
            "min_open_set_unknown_recall": MIN_OPEN_SET_UNKNOWN_RECALL,
            "max_expected_calibration_error": MAX_HELDOUT_SOURCE_CALIBRATION_ERROR,
        },
        "open_set_gate": open_set_gate,
        "robustness_transform_report": robustness,
    }


def _source_robustness_transform_report(source_robustness: dict[str, object]) -> dict[str, object]:
    if not source_robustness:
        return {
            "available": False,
            "passed": False,
            "blockers": ["robustness_transform_report_missing"],
            "passing_transform_count": 0,
            "transforms": {},
            "requirements": _source_robustness_requirements(),
        }
    rows: dict[str, object] = {}
    passing = 0
    blockers: list[str] = []
    for transform, value in sorted(source_robustness.items()):
        row = _object_dict(value)
        samples = _profile_int(row, "samples", 0)
        top1 = _optional_metric(row, "top1_accuracy")
        classified_rate = _optional_metric(row, "classified_rate")
        passed = (
            samples >= MIN_SOURCE_ROBUSTNESS_SAMPLES
            and top1 is not None
            and top1 >= MIN_SOURCE_ROBUSTNESS_TOP1_ACCURACY
            and (classified_rate is None or classified_rate >= MIN_HELDOUT_SOURCE_CLASSIFIED_RATE)
        )
        passing += int(passed)
        rows[transform] = {
            "samples": samples,
            "top1_accuracy": top1,
            "classified_rate": classified_rate,
            "passed": passed,
        }
    if passing < MIN_SOURCE_ROBUSTNESS_TRANSFORMS:
        blockers.append(f"robustness_passing_transforms_below_{MIN_SOURCE_ROBUSTNESS_TRANSFORMS}")
    return {
        "available": True,
        "passed": not blockers,
        "blockers": blockers,
        "passing_transform_count": passing,
        "transforms": rows,
        "requirements": _source_robustness_requirements(),
    }


def _source_robustness_requirements() -> dict[str, object]:
    return {
        "min_passing_transforms": MIN_SOURCE_ROBUSTNESS_TRANSFORMS,
        "min_samples_per_transform": MIN_SOURCE_ROBUSTNESS_SAMPLES,
        "min_top1_accuracy": MIN_SOURCE_ROBUSTNESS_TOP1_ACCURACY,
        "min_classified_rate": MIN_HELDOUT_SOURCE_CLASSIFIED_RATE,
    }


def _apply_source_claim_gate(rows: list[dict[str, object]], gate: dict[str, object]) -> None:
    allowed = bool(gate.get("source_attribution_allowed", False))
    blockers = _string_items(gate.get("blockers"))
    for row in rows:
        decision = str(row.get("source_decision", "insufficient_evidence"))
        open_set_expected = bool(row.get("open_set_expected", False))
        exact_allowed = allowed and decision == "known_source_candidate" and not open_set_expected
        row["exact_generator_claim_allowed"] = exact_allowed
        row["claim_ceiling"] = "source_attribution" if exact_allowed else "source_hint"
        row["claim_gate_blockers"] = blockers
        if not exact_allowed:
            predicted = str(row.get("predicted", "unknown") or "unknown")
            if decision == "known_source_candidate":
                row["claim_wording"] = (
                    f"Source hint only: {predicted} is a closed-set model estimate candidate, "
                    "but exact generator naming is blocked by source-attribution gates."
                )
            elif decision == "unknown_open_set":
                row["claim_wording"] = "Source hint only: unknown/open-set source; no known generator is named."
            else:
                row["claim_wording"] = "Source hint only: insufficient source evidence; no generator should be named."
        row["top_gallery_matches"] = _top_gallery_matches(row)
        row["source_evidence_breakdown"] = _source_evidence_breakdown(row, exact_allowed=exact_allowed)


def _top_gallery_matches(row: dict[str, object]) -> list[dict[str, object]]:
    gallery: list[dict[str, object]] = []
    prototype_matches = row.get("prototype_matches")
    if not isinstance(prototype_matches, list):
        prototype_matches = []
    for match in prototype_matches:
        if not isinstance(match, dict):
            continue
        gallery.append(
            {
                "source": str(match.get("source", "")),
                "path_hash": str(match.get("path_hash", "")),
                "similarity": _profile_float(match, "similarity", 0.0),
                "evidence_kind": "prototype fingerprint",
            }
        )
    if gallery:
        return gallery[:5]
    top_matches = row.get("top_matches")
    if not isinstance(top_matches, list):
        top_matches = []
    for match in top_matches:
        if not isinstance(match, dict):
            continue
        gallery.append(
            {
                "source": str(match.get("source", "")),
                "similarity": _profile_float(match, "similarity", 0.0),
                "probability": _profile_float(match, "probability", 0.0),
                "evidence_kind": "centroid nearest source",
            }
        )
    return gallery[:5]


def _source_evidence_breakdown(row: dict[str, object], *, exact_allowed: bool) -> dict[str, object]:
    decision = str(row.get("source_decision", "insufficient_evidence"))
    top_gallery = _top_gallery_matches(row)
    return {
        "metadata_provenance_source": {
            "available": False,
            "claim_ceiling": "source_hint",
            "exact_generator_claim_allowed": False,
            "evidence": [],
            "limitation": "No trusted provider provenance or metadata source assertion was attached to this source row.",
        },
        "closed_set_pixel_source": {
            "available": decision == "known_source_candidate",
            "claim_ceiling": "source_attribution" if exact_allowed else "source_hint",
            "exact_generator_claim_allowed": exact_allowed,
            "predicted": str(row.get("predicted", "unknown")),
            "confidence": _profile_float(row, "confidence", 0.0),
        },
        "retrieval_fingerprint_gallery": {
            "available": bool(top_gallery),
            "claim_ceiling": "source_hint",
            "exact_generator_claim_allowed": False,
            "matches": top_gallery,
            "limitation": "Gallery/prototype matches are supporting fingerprints, not direct generator proof.",
        },
        "source_hint": {
            "available": True,
            "claim_ceiling": "source_attribution" if exact_allowed else "source_hint",
            "exact_generator_claim_allowed": exact_allowed,
            "wording": str(row.get("claim_wording", "")),
        },
    }


def _refresh_source_claim_gate(payload: dict[str, object], profile: dict[str, object]) -> None:
    source_robustness = _object_dict(payload.get("source_robustness"))
    metrics = _object_dict(payload.get("metrics"))
    open_set_gate = _object_dict(payload.get("open_set_gate"))
    calibration_metrics = _object_dict(payload.get("calibration_metrics"))
    evaluation_scope = _object_dict(payload.get("evaluation_scope"))
    gate = _heldout_source_claim_gate(
        profile,
        evaluation_scope=evaluation_scope,
        samples=_profile_int(payload, "samples", 0),
        metrics=metrics,
        open_set_gate=open_set_gate,
        calibration_metrics=calibration_metrics,
        source_robustness=source_robustness,
    )
    payload["heldout_claim_gate"] = gate
    known_sources = _string_items(payload.get("known_sources"))
    payload["source_claim_policy"] = _source_claim_policy(profile, known_sources, open_set_gate, gate)
    items = payload.get("items")
    if isinstance(items, list):
        rows = [item for item in items if isinstance(item, dict)]
        _apply_source_claim_gate(rows, gate)


def _optional_metric(payload: dict[str, object], key: str) -> float | None:
    value = payload.get(key)
    if value is None or value == "":
        return None
    if not isinstance(value, int | float | str):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _dedupe_strings(items: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            deduped.append(item)
    return deduped


def _source_calibration_metrics(rows: list[dict[str, object]], *, bins: int = 10) -> dict[str, object]:
    if not rows:
        return {
            "sample_count": 0,
            "expected_calibration_error": 0.0,
            "max_calibration_error": 0.0,
            "brier_score": 0.0,
            "reliability_bins": [],
            "abstention_curve": [],
            "notes": ["No labeled source-attribution rows were available for calibration metrics."],
        }
    reliability_bins = []
    total = len(rows)
    ece = 0.0
    max_gap = 0.0
    for index in range(bins):
        lower = index / bins
        upper = (index + 1) / bins
        bin_rows = [
            row
            for row in rows
            if lower <= _row_confidence(row) < upper
            or (index == bins - 1 and _row_confidence(row) == 1.0)
        ]
        samples = len(bin_rows)
        accuracy = sum(1 for row in bin_rows if row.get("correct")) / max(1, samples)
        avg_confidence = sum(_row_confidence(row) for row in bin_rows) / max(1, samples)
        gap = abs(accuracy - avg_confidence) if samples else 0.0
        ece += (samples / total) * gap
        max_gap = max(max_gap, gap)
        reliability_bins.append(
            {
                "bin": index,
                "lower": round(lower, 3),
                "upper": round(upper, 3),
                "samples": samples,
                "accuracy": round(accuracy, 6),
                "avg_confidence": round(avg_confidence, 6),
                "gap": round(gap, 6),
            }
        )
    brier = sum((_row_confidence(row) - (1.0 if row.get("correct") else 0.0)) ** 2 for row in rows) / total
    abstention_curve = []
    for threshold in (0.0, 0.2, 0.4, 0.6, 0.8, 0.9):
        accepted = [
            row
            for row in rows
            if not row.get("unknown") and _row_confidence(row) >= threshold
        ]
        abstention_curve.append(
            {
                "confidence_threshold": threshold,
                "accepted": len(accepted),
                "abstained": total - len(accepted),
                "coverage": round(len(accepted) / total, 6),
                "accuracy": round(sum(1 for row in accepted if row.get("correct")) / max(1, len(accepted)), 6),
            }
        )
    return {
        "sample_count": total,
        "expected_calibration_error": round(ece, 6),
        "max_calibration_error": round(max_gap, 6),
        "brier_score": round(brier, 6),
        "reliability_bins": reliability_bins,
        "abstention_curve": abstention_curve,
        "notes": [
            "ECE and Brier use the top source confidence as a correctness probability.",
            "Abstention accepts only non-unknown predictions above the confidence threshold.",
        ],
    }


def _open_set_metrics(rows: list[dict[str, object]], known_sources: list[str]) -> dict[str, object]:
    known_source_set = set(known_sources)
    unseen_rows = [row for row in rows if str(row.get("expected", "")) not in known_source_set]
    known_rows = [row for row in rows if str(row.get("expected", "")) in known_source_set]
    unknown_predictions = [row for row in rows if bool(row.get("unknown")) or str(row.get("predicted", "")) == "unknown"]
    unseen_unknown = [row for row in unseen_rows if row in unknown_predictions]
    known_unknown = [row for row in known_rows if row in unknown_predictions]
    false_attributions = [
        row
        for row in unseen_rows
        if str(row.get("predicted", "")) not in {"unknown", "unavailable", ""}
    ]
    unseen_labels = sorted({str(row.get("expected", "")) for row in unseen_rows if row.get("expected")})
    return {
        "known_sources": known_sources,
        "unseen_source_labels": unseen_labels,
        "known_samples": len(known_rows),
        "unseen_samples": len(unseen_rows),
        "unknown_predictions": len(unknown_predictions),
        "unseen_unknown_predictions": len(unseen_unknown),
        "known_unknown_predictions": len(known_unknown),
        "unknown_precision": len(unseen_unknown) / max(1, len(unknown_predictions)),
        "unknown_recall": len(unseen_unknown) / max(1, len(unseen_rows)),
        "false_attribution_rate": len(false_attributions) / max(1, len(unseen_rows)),
        "false_attributions": false_attributions[:100],
        "known_reject_rate": len(known_unknown) / max(1, len(known_rows)),
        "notes": [
            "Rows whose source_label is absent from the trained classes are treated as open-set/unseen generators.",
            "false_attribution_rate counts unseen generators that were forced into a known source instead of rejected as unknown.",
        ],
    }


def write_source_attribution_eval(
    root: Path | str,
    model_path: Path | str,
    output_path: Path | str,
    *,
    manifest_path: Path | str | None = None,
    holdout_manifest_path: Path | str | None = None,
    split: str | None = None,
) -> dict[str, object]:
    payload = evaluate_source_attribution_model(
        root,
        model_path,
        manifest_path=manifest_path,
        holdout_manifest_path=holdout_manifest_path,
        split=split,
    )
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def build_source_robustness_plan(
    root: Path | str,
    *,
    manifest_path: Path | str | None = None,
    split: str | None = None,
) -> dict[str, object]:
    root_path = Path(root)
    summary, records = (
        load_dataset_manifest(manifest_path, root=root_path)
        if manifest_path
        else discover_dataset(root_path)
    )
    split_filter = _split_filter(split)
    items = []
    for record in _records_for_split(records, split_filter):
        if Path(record.path).suffix.lower() not in IMAGE_DATASET_EXTENSIONS or not record.source_label:
            continue
        items.append(
            {
                "path": record.path,
                "source_label": record.source_label,
                "split": record.split,
                "variant_targets": {
                    transform: str(root_path / transform / _relative_path_for_plan(Path(record.path), root_path))
                    for transform in ROBUSTNESS_TRANSFORMS
                },
            }
        )
    return {
        "version": "source-attribution-robustness-plan-v1",
        "summary": summary.to_json(),
        "split_filter": split_filter,
        "transforms": ROBUSTNESS_TRANSFORMS,
        "items": items,
        "notes": [
            "Generate variants externally and place them under folders named by transform.",
            "Run source-robustness with the same model to measure per-transform source attribution drops.",
        ],
    }


def evaluate_source_robustness_model(
    root: Path | str,
    model_path: Path | str,
    *,
    manifest_path: Path | str | None = None,
    split: str | None = None,
) -> dict[str, object]:
    profile = load_source_attribution_model(model_path)
    payload = evaluate_source_attribution_model(root, model_path, manifest_path=manifest_path, split=split)
    transform_rows: dict[str, list[dict[str, object]]] = {}
    items = payload.get("items")
    if not isinstance(items, list):
        items = []
    for row in items:
        if not isinstance(row, dict):
            continue
        transform = _transform_for_path(str(row.get("path", "")))
        if transform:
            transform_rows.setdefault(transform, []).append(row)
    payload["source_robustness"] = {
        transform: _source_rows_metrics(rows)
        for transform, rows in sorted(transform_rows.items())
    }
    payload["robustness_transforms"] = ROBUSTNESS_TRANSFORMS
    _refresh_source_claim_gate(payload, profile)
    return payload


def write_source_robustness_plan(path: Path | str, root: Path | str, **kwargs: Unpack[_SourceWriteOptions]) -> dict[str, object]:
    payload = build_source_robustness_plan(root, **kwargs)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_source_robustness_eval(path: Path | str, root: Path | str, model_path: Path | str, **kwargs: Unpack[_SourceWriteOptions]) -> dict[str, object]:
    payload = evaluate_source_robustness_model(root, model_path, **kwargs)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def load_source_attribution_model(path: Path | str) -> dict[str, object]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("type") != SOURCE_MODEL_TYPE:
        raise ValueError(f"unsupported source attribution model: {payload.get('type')}")
    return payload


def predict_source_attribution(profile: dict[str, object], image_path: Path | str) -> SourceModelPrediction:
    if profile.get("type") != SOURCE_MODEL_TYPE:
        return SourceModelPrediction(False, "", 0.0, 0, {}, {}, [], [], False, "unsupported source attribution profile", [])
    if profile.get("feature_version") != SOURCE_FEATURE_VERSION:
        version = str(profile.get("feature_version") or "missing")
        return SourceModelPrediction(
            False,
            "",
            0.0,
            0,
            {},
            {},
            [],
            [],
            False,
            f"source attribution profile feature version mismatch: {version} != {SOURCE_FEATURE_VERSION}",
            ["retrain the source attribution model with the current feature extractor"],
        )
    if not bool(profile.get("ready", False)):
        blockers = _string_items(profile.get("ready_blockers"))
        if not blockers:
            blockers = ["source attribution profile is not marked ready=true"]
        return SourceModelPrediction(False, "", 0.0, 0, {}, {}, [], [], False, "source attribution model is not ready", blockers)
    classes = _object_dict(profile.get("classes"))
    if not classes:
        return SourceModelPrediction(False, "", 0.0, 0, {}, {}, [], [], False, "source attribution model has no classes", [])
    max_side = _profile_int(profile, "max_side", DEFAULT_SOURCE_MAX_SIDE)
    vector_payload = image_source_feature_vector(image_path, max_side=max_side)
    if not vector_payload["available"]:
        return SourceModelPrediction(
            False,
            "",
            0.0,
            0,
            {},
            {},
            [],
            [],
            False,
            "source attribution features unavailable",
            _string_items(vector_payload.get("limitations")),
        )

    vector = _float_list(vector_payload.get("vector"))
    width_limitations = _profile_vector_width_limitations(classes, len(vector))
    if width_limitations:
        return SourceModelPrediction(False, "", 0.0, 0, {}, {}, [], [], False, "source attribution feature vector width mismatch", width_limitations)
    similarities = {}
    for label, payload in classes.items():
        if not isinstance(payload, dict):
            continue
        centroid = payload.get("centroid")
        if not isinstance(centroid, list):
            continue
        similarities[str(label)] = _cosine(vector, [float(value) for value in centroid])
    if not similarities:
        return SourceModelPrediction(False, "", 0.0, 0, {}, {}, [], [], False, "source attribution model has no usable centroids", [])

    probabilities = _softmax_scores(similarities)
    ranked = sorted(similarities.items(), key=lambda item: item[1], reverse=True)
    top_label, top_similarity = ranked[0]
    second_similarity = ranked[1][1] if len(ranked) > 1 else 0.0
    margin = top_similarity - second_similarity
    calibration = _object_dict(profile.get("calibration"))
    source_calibration = _source_calibration(calibration, top_label)
    min_similarity = _profile_float(source_calibration, "min_similarity", _profile_float(calibration, "min_similarity", 0.0))
    min_margin = _profile_float(source_calibration, "min_margin", _profile_float(calibration, "min_margin", 0.0))
    unknown = top_similarity < min_similarity or (len(ranked) > 1 and margin < min_margin)
    source = "unknown" if unknown else top_label
    confidence = _prediction_confidence(top_similarity, margin, min_similarity, min_margin, unknown=unknown)
    real_label = str(profile.get("real_label") or "real-camera")
    ai_score = int(round(100 * (1.0 - probabilities.get(real_label, 0.0)))) if real_label in probabilities else (50 if unknown else 100)
    top_matches: list[dict[str, object]] = [
        {
            "source": label,
            "similarity": round(score, 6),
            "probability": round(probabilities.get(label, 0.0), 6),
            "source_threshold": _source_calibration(calibration, label),
        }
        for label, score in ranked
    ]
    prototype_matches = _prototype_matches(classes, vector)
    return SourceModelPrediction(
        True,
        source,
        confidence,
        max(0, min(100, ai_score)),
        probabilities,
        similarities,
        top_matches,
        prototype_matches,
        unknown,
        f"source centroid top={top_label} similarity={top_similarity:.3f} margin={margin:.3f}; prototype_matches={len(prototype_matches)}",
        _string_items(profile.get("limitations")),
    )


def image_source_feature_vector(path: Path | str, *, max_side: int = DEFAULT_SOURCE_MAX_SIDE) -> dict[str, object]:
    raster, limitations = _load_raster(Path(path), max_side=max_side)
    if raster is None:
        return {"available": False, "vector": [], "limitations": limitations}
    if raster.width < 8 or raster.height < 8:
        return {"available": False, "vector": [], "limitations": ["image is too small for source attribution features"]}
    vector = _source_features(raster)
    return {
        "available": True,
        "feature_version": SOURCE_FEATURE_VERSION,
        "width": raster.width,
        "height": raster.height,
        "vector": _normalize_vector(vector),
        "limitations": limitations,
    }


def _source_features(raster: PixelRaster) -> list[float]:
    pixels = raster.pixels
    luminance = _luminance_values(raster)
    edges = _edge_values(luminance, raster.width, raster.height)
    lum_mean, lum_stdev = _basic_stats(luminance)
    edge_mean, edge_stdev = _basic_stats(edges)
    features = [
        raster.width / max(1, max(raster.width, raster.height)),
        raster.height / max(1, max(raster.width, raster.height)),
        lum_mean / 255.0,
        lum_stdev / 128.0,
        edge_mean / 255.0,
        edge_stdev / 128.0,
    ]
    features.extend(_channel_moments(pixels))
    features.extend(_low_bit_histogram(pixels))
    features.extend(_luminance_histogram(luminance, bins=12))
    features.extend(_residual_histogram(edges))
    features.extend(_second_order_features(luminance, raster.width, raster.height))
    features.extend(_block_boundary_features(luminance, raster.width, raster.height))
    features.extend(_channel_relationship_features(pixels))
    features.extend(_gradient_orientation_features(luminance, raster.width, raster.height))
    features.extend(_patch_distribution_features(luminance, raster.width, raster.height))
    return features


def _channel_moments(pixels: tuple[tuple[int, int, int], ...]) -> list[float]:
    features = []
    for channel in range(3):
        values = [pixel[channel] for pixel in pixels]
        mean, stdev = _basic_stats(values)
        features.extend([mean / 255.0, stdev / 128.0])
    return features


def _low_bit_histogram(pixels: tuple[tuple[int, int, int], ...]) -> list[float]:
    counts = [[0, 0, 0, 0] for _ in range(3)]
    bit_counts = [[0, 0, 0] for _ in range(3)]
    for pixel in pixels:
        for channel, value in enumerate(pixel):
            counts[channel][value & 3] += 1
            for bit in range(3):
                if value & (1 << bit):
                    bit_counts[channel][bit] += 1
    total = max(1, len(pixels))
    features: list[float] = []
    for channel in range(3):
        features.extend(count / total for count in counts[channel])
        features.extend(count / total for count in bit_counts[channel])
    return features


def _luminance_histogram(luminance: list[float], *, bins: int) -> list[float]:
    counts = [0] * bins
    for value in luminance:
        index = min(bins - 1, max(0, int(value / 256.0 * bins)))
        counts[index] += 1
    total = max(1, len(luminance))
    return [count / total for count in counts]


def _residual_histogram(values: list[float]) -> list[float]:
    thresholds = [1, 2, 4, 8, 16, 32, 64]
    counts = [0] * (len(thresholds) + 1)
    for value in values:
        index = 0
        while index < len(thresholds) and value >= thresholds[index]:
            index += 1
        counts[index] += 1
    total = max(1, len(values))
    return [count / total for count in counts]


def _second_order_features(luminance: list[float], width: int, height: int) -> list[float]:
    values = []
    for y in range(height):
        row = y * width
        for x in range(1, width - 1):
            values.append(abs(luminance[row + x - 1] - 2 * luminance[row + x] + luminance[row + x + 1]))
    for y in range(1, height - 1):
        for x in range(width):
            values.append(abs(luminance[(y - 1) * width + x] - 2 * luminance[y * width + x] + luminance[(y + 1) * width + x]))
    mean, stdev = _basic_stats(values)
    return [mean / 255.0, stdev / 128.0, *_residual_histogram(values)]


def _block_boundary_features(luminance: list[float], width: int, height: int, *, block: int = 8) -> list[float]:
    boundary = []
    interior = []
    for y in range(height):
        row = y * width
        for x in range(width - 1):
            target = boundary if (x + 1) % block == 0 else interior
            target.append(abs(luminance[row + x] - luminance[row + x + 1]))
    for y in range(height - 1):
        for x in range(width):
            target = boundary if (y + 1) % block == 0 else interior
            target.append(abs(luminance[y * width + x] - luminance[(y + 1) * width + x]))
    boundary_mean, boundary_stdev = _basic_stats(boundary)
    interior_mean, interior_stdev = _basic_stats(interior)
    return [
        boundary_mean / 255.0,
        boundary_stdev / 128.0,
        interior_mean / 255.0,
        interior_stdev / 128.0,
        boundary_mean / max(1.0, interior_mean),
    ]


def _channel_relationship_features(pixels: tuple[tuple[int, int, int], ...]) -> list[float]:
    channels = [[pixel[index] for pixel in pixels] for index in range(3)]
    features: list[float] = []
    for left, right in ((0, 1), (0, 2), (1, 2)):
        diffs = [channels[left][index] - channels[right][index] for index in range(len(pixels))]
        abs_diffs = [abs(value) for value in diffs]
        mean, stdev = _basic_stats(diffs)
        abs_mean, abs_stdev = _basic_stats(abs_diffs)
        features.extend(
            [
                mean / 255.0,
                stdev / 128.0,
                abs_mean / 255.0,
                abs_stdev / 128.0,
                _pearson(channels[left], channels[right]),
            ]
        )
    return features


def _gradient_orientation_features(luminance: list[float], width: int, height: int) -> list[float]:
    bins = [0.0] * 8
    magnitudes = []
    if width < 3 or height < 3:
        return bins + [0.0, 0.0]
    for y in range(1, height - 1):
        row = y * width
        for x in range(1, width - 1):
            gx = luminance[row + x + 1] - luminance[row + x - 1]
            gy = luminance[(y + 1) * width + x] - luminance[(y - 1) * width + x]
            magnitude = math.sqrt(gx * gx + gy * gy)
            if magnitude <= 1e-6:
                continue
            angle = (math.atan2(gy, gx) + math.pi) / (2.0 * math.pi)
            bins[min(len(bins) - 1, int(angle * len(bins)))] += magnitude
            magnitudes.append(magnitude)
    total = sum(bins) or 1.0
    mag_mean, mag_stdev = _basic_stats(magnitudes)
    return [value / total for value in bins] + [mag_mean / 255.0, mag_stdev / 128.0]


def _patch_distribution_features(luminance: list[float], width: int, height: int, *, grid: int = 4) -> list[float]:
    patch_means = []
    patch_stdevs = []
    patch_edges = []
    for gy in range(grid):
        y0 = int(gy * height / grid)
        y1 = max(y0 + 1, int((gy + 1) * height / grid))
        for gx in range(grid):
            x0 = int(gx * width / grid)
            x1 = max(x0 + 1, int((gx + 1) * width / grid))
            values = [luminance[y * width + x] for y in range(y0, min(y1, height)) for x in range(x0, min(x1, width))]
            mean, stdev = _basic_stats(values)
            edge_values = []
            for y in range(y0, min(y1, height)):
                row = y * width
                for x in range(x0, min(x1 - 1, width - 1)):
                    edge_values.append(abs(luminance[row + x] - luminance[row + x + 1]))
            for y in range(y0, min(y1 - 1, height - 1)):
                for x in range(x0, min(x1, width)):
                    edge_values.append(abs(luminance[y * width + x] - luminance[(y + 1) * width + x]))
            edge_mean, _ = _basic_stats(edge_values)
            patch_means.append(mean)
            patch_stdevs.append(stdev)
            patch_edges.append(edge_mean)
    return [
        *_distribution_summary(patch_means, scale=255.0),
        *_distribution_summary(patch_stdevs, scale=128.0),
        *_distribution_summary(patch_edges, scale=255.0),
    ]


def _distribution_summary(values: list[float], *, scale: float) -> list[float]:
    if not values:
        return [0.0] * 6
    ordered = sorted(values)
    mean, stdev = _basic_stats(values)
    return [
        min(values) / scale,
        _percentile(ordered, 0.25) / scale,
        _percentile(ordered, 0.50) / scale,
        _percentile(ordered, 0.75) / scale,
        max(values) / scale,
        stdev / max(1.0, mean),
    ]


def _pearson(left: list[int], right: list[int]) -> float:
    if not left or len(left) != len(right):
        return 0.0
    left_mean, left_stdev = _basic_stats(left)
    right_mean, right_stdev = _basic_stats(right)
    denom = left_stdev * right_stdev
    if denom <= 1e-9:
        return 0.0
    covariance = sum((left[index] - left_mean) * (right[index] - right_mean) for index in range(len(left))) / len(left)
    return max(-1.0, min(1.0, covariance / denom))


def _calibrate_thresholds(classes: dict[str, object], training_vectors: list[tuple[str, list[float]]]) -> dict[str, object]:
    similarities = []
    margins = []
    per_source_values: dict[str, dict[str, list[float]]] = {}
    for expected, vector in training_vectors:
        scores = []
        for label, payload in classes.items():
            if not isinstance(payload, dict) or not isinstance(payload.get("centroid"), list):
                continue
            scores.append((label, _cosine(vector, [float(value) for value in payload["centroid"]])))
        scores.sort(key=lambda item: item[1], reverse=True)
        own = next((score for label, score in scores if label == expected), 0.0)
        other = next((score for label, score in scores if label != expected), 0.0)
        similarities.append(own)
        source_values = per_source_values.setdefault(expected, {"similarities": [], "margins": []})
        source_values["similarities"].append(own)
        if len(scores) > 1:
            margin = own - other
            margins.append(margin)
            source_values["margins"].append(margin)
    per_source = {
        label: {
            "min_similarity": round(max(0.0, _percentile(values["similarities"], 0.05) - 0.04), 6) if values["similarities"] else 0.0,
            "min_margin": round(max(0.01, _percentile(values["margins"], 0.05) * 0.4), 6) if values["margins"] else 0.05,
            "training_samples": len(values["similarities"]),
        }
        for label, values in sorted(per_source_values.items())
    }
    return {
        "min_similarity": round(max(0.0, _percentile(similarities, 0.05) - 0.04), 6) if similarities else 0.0,
        "min_margin": round(max(0.01, _percentile(margins, 0.05) * 0.4), 6) if margins else 0.05,
        "training_samples": len(training_vectors),
        "per_source": per_source,
    }


def _prototype_payloads(label: str, vectors: list[list[float]], paths: list[str], *, limit: int = 8) -> list[dict[str, object]]:
    payloads = []
    for index, vector in enumerate(vectors[:limit]):
        path = paths[index] if index < len(paths) else ""
        payloads.append(
            {
                "id": f"{label}:{index}",
                **_privacy_safe_path_payload(path),
                "vector": [round(float(value), 8) for value in vector],
            }
        )
    return payloads


def _source_calibration(calibration: dict[str, object], label: str) -> dict[str, object]:
    per_source = calibration.get("per_source") if isinstance(calibration.get("per_source"), dict) else {}
    source = per_source.get(label) if isinstance(per_source, dict) else {}
    if not isinstance(source, dict):
        source = {}
    return {
        "min_similarity": float(source.get("min_similarity", calibration.get("min_similarity", 0.0)) or 0.0),
        "min_margin": float(source.get("min_margin", calibration.get("min_margin", 0.0)) or 0.0),
        "training_samples": int(source.get("training_samples", 0) or 0),
    }


def _prototype_matches(classes: dict[str, object], vector: list[float], *, limit: int = 5) -> list[dict[str, object]]:
    matches = []
    for label, payload in classes.items():
        if not isinstance(payload, dict):
            continue
        prototypes = payload.get("prototypes")
        if not isinstance(prototypes, list):
            continue
        for prototype in prototypes:
            if not isinstance(prototype, dict) or not isinstance(prototype.get("vector"), list):
                continue
            prototype_vector = [float(value) for value in prototype["vector"]]
            matches.append(
                {
                    "source": str(label),
                    "prototype_id": str(prototype.get("id") or ""),
                    **_prototype_privacy_payload(prototype),
                    "similarity": round(_cosine(vector, prototype_vector), 6),
                }
            )
    matches.sort(key=lambda item: float(item["similarity"]), reverse=True)
    return matches[:limit]


def _privacy_safe_path_payload(path: str) -> dict[str, object]:
    if not path:
        return {"path_hash": "", "privacy_safe": True}
    digest = hashlib.sha256(path.encode("utf-8", errors="replace")).hexdigest()[:16]
    return {"path_hash": digest, "privacy_safe": True}


def _prototype_privacy_payload(prototype: dict[str, object]) -> dict[str, object]:
    if isinstance(prototype.get("path_hash"), str):
        return {
            "path_hash": str(prototype.get("path_hash") or ""),
            "privacy_safe": bool(prototype.get("privacy_safe", True)),
        }
    return _privacy_safe_path_payload(str(prototype.get("path") or ""))


def _profile_vector_width_limitations(classes: dict[str, object], width: int) -> list[str]:
    limitations = []
    for label, payload in classes.items():
        if not isinstance(payload, dict):
            continue
        centroid = payload.get("centroid")
        if isinstance(centroid, list) and len(centroid) != width:
            limitations.append(f"{label} centroid width {len(centroid)} != feature width {width}")
        prototypes = payload.get("prototypes")
        if not isinstance(prototypes, list):
            continue
        for index, prototype in enumerate(prototypes):
            if not isinstance(prototype, dict):
                continue
            vector = prototype.get("vector")
            if isinstance(vector, list) and len(vector) != width:
                limitations.append(f"{label} prototype {index} width {len(vector)} != feature width {width}")
    return limitations[:8]


def _source_ready_blockers(
    classes: dict[str, object],
    image_source_labels: dict[str, int],
    *,
    min_class_count: int,
) -> list[str]:
    blockers = []
    if "real-camera" not in classes:
        real_count = image_source_labels.get("real-camera", 0)
        blockers.append(
            "missing real-camera class"
            if real_count == 0
            else f"real-camera has fewer than {min_class_count} image records"
        )
    ai_labels = sorted(label for label in classes if label != "real-camera")
    if len(ai_labels) < 2:
        blockers.append(f"need at least 2 AI source classes, found {len(ai_labels)}")
    skipped_labels = sorted(label for label, count in image_source_labels.items() if label not in classes and count > 0)
    for label in skipped_labels[:8]:
        blockers.append(f"{label} has fewer than {min_class_count} image records")
    return blockers


def _evaluation_scope(
    profile: dict[str, object],
    root_path: Path,
    *,
    manifest_path: Path | str | None,
    split_filter: list[str],
    holdout_manifest_path: Path | str | None,
) -> dict[str, object]:
    training_scope = _object_dict(profile.get("training_scope"))
    training_manifest = str(profile.get("manifest_path") or "")
    training_root = str(profile.get("root") or "")
    eval_manifest = str(manifest_path) if manifest_path else ""
    same_manifest = bool(training_manifest and eval_manifest and _same_resolved_path(training_manifest, eval_manifest))
    same_root_without_manifest = not eval_manifest and bool(training_root) and _same_resolved_path(training_root, str(root_path))
    training_split = _string_items(training_scope.get("split_filter"))
    split_overlap = bool(not training_split or not split_filter or set(training_split).intersection(split_filter))
    holdout = bool(holdout_manifest_path)
    resubstitution = (same_manifest and split_overlap and not holdout) or same_root_without_manifest
    overfit_risk = "high" if resubstitution else ("medium" if same_manifest and split_overlap else "low")
    warning = (
        "source-eval is evaluating on the training manifest/root; metrics are a resubstitution smoke check and are not claimable validation."
        if resubstitution
        else ""
    )
    return {
        "training_manifest_path": training_manifest,
        "evaluation_manifest_path": eval_manifest,
        "training_root": training_root,
        "evaluation_root": str(root_path),
        "training_split_filter": training_split,
        "evaluation_split_filter": split_filter,
        "holdout": holdout,
        "resubstitution": resubstitution,
        "overfit_indicator": {
            "risk": overfit_risk,
            "same_manifest": same_manifest,
            "split_overlap": split_overlap,
            "guidance": "Use a held-out manifest or a non-overlapping split such as --split test before making source-attribution claims.",
        },
        "warning": warning,
    }


def _same_resolved_path(left: str, right: str) -> bool:
    if not left or not right:
        return False
    try:
        return Path(left).expanduser().resolve(strict=False) == Path(right).expanduser().resolve(strict=False)
    except OSError:
        return Path(left).expanduser() == Path(right).expanduser()


def _split_filter(split: str | None) -> list[str]:
    if split is None:
        return []
    return sorted({item.strip().lower() for item in split.split(",") if item.strip()})


def _records_for_split(records: list[DatasetRecord], split_filter: list[str]) -> list[DatasetRecord]:
    if not split_filter:
        return list(records)
    return [record for record in records if str(record.split).lower() in split_filter]


def _relative_path_for_plan(path: Path, root_path: Path) -> Path:
    try:
        return path.relative_to(root_path)
    except ValueError:
        return Path(path.name)


def _transform_for_path(path: str) -> str | None:
    parts = {part.lower() for part in Path(path).parts}
    for transform in ROBUSTNESS_TRANSFORMS:
        if transform in parts:
            return transform
    return None


def _source_rows_metrics(rows: list[dict[str, object]]) -> dict[str, object]:
    samples = len(rows)
    correct = sum(1 for row in rows if row.get("correct"))
    unknown = sum(1 for row in rows if row.get("unknown"))
    confidence = sum(_row_confidence(row) for row in rows)
    return {
        "samples": samples,
        "top1_accuracy": correct / max(1, samples),
        "unknown_reject_rate": unknown / max(1, samples),
        "classified_rate": (samples - unknown) / max(1, samples),
        "mean_confidence": confidence / max(1, samples),
    }


def _mean_vector(vectors: list[list[float]]) -> list[float]:
    if not vectors:
        return []
    width = len(vectors[0])
    return [sum(vector[index] for vector in vectors) / len(vectors) for index in range(width)]


def _normalize_vector(values: list[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in values))
    if norm <= 1e-12:
        return [0.0 for _ in values]
    return [value / norm for value in values]


def _cosine(left: list[float], right: list[float]) -> float:
    width = min(len(left), len(right))
    if width == 0:
        return 0.0
    return sum(left[index] * right[index] for index in range(width))


def _softmax_scores(scores: dict[str, float]) -> dict[str, float]:
    if not scores:
        return {}
    temperature = 12.0
    shifted = {label: (score - max(scores.values())) * temperature for label, score in scores.items()}
    exps = {label: math.exp(max(-80.0, min(80.0, value))) for label, value in shifted.items()}
    total = sum(exps.values())
    return {label: value / max(1e-12, total) for label, value in exps.items()}


def _prediction_confidence(top_similarity: float, margin: float, min_similarity: float, min_margin: float, *, unknown: bool) -> float:
    similarity_score = max(0.0, min(1.0, (top_similarity - min_similarity) / max(1e-6, 1.0 - min_similarity)))
    margin_score = max(0.0, min(1.0, margin / max(1e-6, min_margin * 3)))
    confidence = 0.65 * similarity_score + 0.35 * margin_score
    if unknown:
        confidence *= 0.5
    return round(max(0.0, min(1.0, confidence)), 6)


def _percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(round((len(ordered) - 1) * q))))
    return ordered[index]
