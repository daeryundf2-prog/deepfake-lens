from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict, Unpack

from .calibration import (
    calibration_readiness,
    calibrate_threshold,
    score_distribution,
    threshold_operating_points,
)
from .datasets import (
    IMAGE_DATASET_EXTENSIONS,
    discover_dataset,
    is_negative_label,
    is_positive_label,
    load_dataset_manifest,
)
from .source_model import (
    DEFAULT_SOURCE_MAX_SIDE,
    SOURCE_FEATURE_VERSION,
    _cosine,
    _mean_vector,
    _normalize_vector,
    _records_for_split,
    _split_filter,
    image_source_feature_vector,
)


DETECTOR_MODEL_TYPE = "deepfake-lens-pixel-detector-v1"
DEFAULT_PROTOTYPES_PER_CLASS = 512
KNN_NEIGHBORS = 9
SIMILARITY_TEMPERATURE = 24.0


class _DetectorWriteOptions(TypedDict, total=False):
    manifest_path: Path | str | None
    max_side: int
    min_class_count: int
    target_false_positive_rate: float
    split: str | None


def _float_list(value: object) -> list[float]:
    if not isinstance(value, list):
        return []
    return [float(item) for item in value]


def _string_items(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _object_dict(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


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


@dataclass(frozen=True)
class PixelDetectorPrediction:
    available: bool
    score: int
    confidence: float
    detail: str
    limitations: list[str]
    similarities: dict[str, float]
    probabilities: dict[str, float]


def train_pixel_detector_model(
    root: Path | str,
    *,
    manifest_path: Path | str | None = None,
    max_side: int = DEFAULT_SOURCE_MAX_SIDE,
    min_class_count: int = 1,
    target_false_positive_rate: float = 0.05,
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
    vectors_by_class: dict[str, list[list[float]]] = {"ai": [], "real": []}
    paths_by_class: dict[str, list[str]] = {"ai": [], "real": []}
    skipped: list[dict[str, object]] = []
    for record in records:
        path = Path(record.path)
        if path.suffix.lower() not in IMAGE_DATASET_EXTENSIONS:
            continue
        label = "ai" if is_positive_label(record.label) else "real" if is_negative_label(record.label) else ""
        if not label:
            skipped.append({"path": record.path, "reason": "unknown label"})
            continue
        vector_payload = image_source_feature_vector(path, max_side=max_side)
        if not vector_payload["available"]:
            skipped.append(
                {
                    "path": record.path,
                    "reason": "; ".join(_string_items(vector_payload.get("limitations"))),
                }
            )
            continue
        vectors_by_class[label].append(_float_list(vector_payload.get("vector")))
        paths_by_class[label].append(record.path)

    classes: dict[str, object] = {}
    for label, vectors in sorted(vectors_by_class.items()):
        if len(vectors) < min_class_count:
            continue
        classes[label] = {
            "count": len(vectors),
            "centroid": _normalize_vector(_mean_vector(vectors)),
            "prototypes": _detector_prototypes(label, vectors, paths_by_class.get(label, [])),
        }

    ready_blockers = _ready_blockers(vectors_by_class, min_class_count=min_class_count)
    ready = not ready_blockers
    training_scores = [
        (_score_from_vector(vector, classes, exclude=(label, index)), label == "ai")
        for label, vectors in vectors_by_class.items()
        for index, vector in enumerate(vectors)
        if ready
    ]
    calibration = (
        calibrate_threshold(training_scores, target_false_positive_rate=target_false_positive_rate)
        if training_scores
        else None
    )
    metrics: dict[str, float | int | None] = calibration.metrics if calibration else {"samples": len(training_scores)}
    return {
        "type": DETECTOR_MODEL_TYPE,
        "name": "Deepfake Lens local pixel detector MVP",
        "feature_version": SOURCE_FEATURE_VERSION,
        "root": str(root_path),
        "manifest_path": str(manifest_path) if manifest_path else "",
        "training_scope": {
            "split_filter": split_filter,
            "records": len(records),
            "manifest_path": str(manifest_path) if manifest_path else "",
            "root": str(root_path),
        },
        "max_side": max_side,
        "min_class_count": min_class_count,
        "target_false_positive_rate": target_false_positive_rate,
        "threshold": calibration.threshold if calibration else 67,
        "summary": summary.to_json(),
        "class_counts": {label: len(vectors) for label, vectors in sorted(vectors_by_class.items())},
        "classes": classes,
        "ready": ready,
        "ready_blockers": ready_blockers,
        "calibration": calibration.to_json() if calibration else {},
        "calibration_readiness": (
            calibration_readiness(training_scores, metrics)
            if training_scores
            else {"status": "limited_calibration", "issues": ["no_training_scores"]}
        ),
        "score_distribution": score_distribution(training_scores),
        "threshold_operating_points": threshold_operating_points(training_scores) if training_scores else [],
        "metrics": metrics,
        "limitations": [
            "This is a dependency-light local distribution/prototype detector, not a neural forensic checkpoint.",
            "Use a non-overlapping holdout split before making detector-quality claims.",
            "Post-processing, screenshots, resizing, and recompression can shift the score distribution.",
        ],
        "skipped": skipped[:200],
    }


def write_pixel_detector_model(
    root: Path | str,
    output_path: Path | str,
    **kwargs: Unpack[_DetectorWriteOptions],
) -> dict[str, object]:
    payload = train_pixel_detector_model(root, **kwargs)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def predict_pixel_detector(profile: dict[str, object], image_path: Path | str) -> PixelDetectorPrediction:
    if profile.get("type") != DETECTOR_MODEL_TYPE:
        return PixelDetectorPrediction(False, 0, 0.0, "unsupported pixel detector profile", [], {}, {})
    if profile.get("feature_version") != SOURCE_FEATURE_VERSION:
        version = str(profile.get("feature_version") or "missing")
        return PixelDetectorPrediction(
            False,
            0,
            0.0,
            f"pixel detector profile feature version mismatch: {version} != {SOURCE_FEATURE_VERSION}",
            ["retrain the pixel detector with the current feature extractor"],
            {},
            {},
        )
    if not bool(profile.get("ready", False)):
        blockers = _string_items(profile.get("ready_blockers"))
        if not blockers:
            blockers = ["pixel detector profile is not marked ready=true"]
        return PixelDetectorPrediction(False, 0, 0.0, "pixel detector model is not ready", blockers, {}, {})
    classes = _object_dict(profile.get("classes"))
    if not {"ai", "real"}.issubset(classes):
        return PixelDetectorPrediction(False, 0, 0.0, "pixel detector profile needs ai and real centroids", [], {}, {})
    vector_payload = image_source_feature_vector(
        image_path,
        max_side=_profile_int(profile, "max_side", DEFAULT_SOURCE_MAX_SIDE),
    )
    if not vector_payload["available"]:
        return PixelDetectorPrediction(
            False,
            0,
            0.0,
            "pixel detector features unavailable",
            _string_items(vector_payload.get("limitations")),
            {},
            {},
        )
    vector = _float_list(vector_payload.get("vector"))
    width_limitations = _profile_vector_width_limitations(classes, len(vector))
    if width_limitations:
        return PixelDetectorPrediction(False, 0, 0.0, "pixel detector feature vector width mismatch", width_limitations, {}, {})
    similarities = {
        label: _cosine(vector, [float(value) for value in payload.get("centroid", [])])
        for label, payload in classes.items()
        if isinstance(payload, dict) and isinstance(payload.get("centroid"), list)
    }
    if "ai" not in similarities or "real" not in similarities:
        return PixelDetectorPrediction(False, 0, 0.0, "pixel detector centroids are incomplete", [], similarities, {})
    score = _score_from_vector(vector, classes)
    probability_ai = max(0.0, min(1.0, score / 100.0))
    probabilities = {"ai": probability_ai, "real": 1.0 - probability_ai}
    confidence = max(0.0, min(1.0, abs(probabilities["ai"] - probabilities["real"])))
    margin = similarities["ai"] - similarities["real"]
    neighbors = _prototype_neighbors(vector, classes, limit=KNN_NEIGHBORS)
    neighbor_detail = ""
    if neighbors:
        ai_votes = sum(1 for row in neighbors if row["label"] == "ai")
        neighbor_detail = f"; prototype_knn={ai_votes}/{len(neighbors)} ai votes"
    return PixelDetectorPrediction(
        True,
        score,
        confidence,
        f"pixel detector score={score}; ai-real similarity margin={margin:.4f}{neighbor_detail}",
        _string_items(profile.get("limitations")),
        {label: round(value, 6) for label, value in similarities.items()},
        {label: round(value, 6) for label, value in probabilities.items()},
    )


def _score_from_vector(vector: list[float], classes: dict[str, object], *, exclude: tuple[str, int] | None = None) -> int:
    similarities = {
        label: _cosine(vector, _float_list(payload.get("centroid")))
        for label, payload in classes.items()
        if isinstance(payload, dict) and isinstance(payload.get("centroid"), list)
    }
    if "ai" not in similarities or "real" not in similarities:
        return 0
    centroid_score = _binary_similarity_score(similarities["ai"], similarities["real"])
    prototype_score = _prototype_score(vector, classes, exclude=exclude)
    if prototype_score is None:
        return centroid_score
    return max(0, min(100, int(round(0.35 * centroid_score + 0.65 * prototype_score))))


def _binary_similarity_score(ai_similarity: float, real_similarity: float) -> int:
    margin = max(-4.0, min(4.0, (ai_similarity - real_similarity) * SIMILARITY_TEMPERATURE))
    probability = 1.0 / (1.0 + math.exp(-margin))
    return max(0, min(100, int(round(100.0 * probability))))


def _prototype_score(vector: list[float], classes: dict[str, object], *, exclude: tuple[str, int] | None = None) -> int | None:
    neighbors = _prototype_neighbors(vector, classes, limit=KNN_NEIGHBORS, exclude=exclude)
    if not neighbors:
        return None
    ai_neighbors = [_profile_float(row, "similarity", 0.0) for row in neighbors if row["label"] == "ai"]
    real_neighbors = [_profile_float(row, "similarity", 0.0) for row in neighbors if row["label"] == "real"]
    ai_similarity = max(ai_neighbors) if ai_neighbors else None
    real_similarity = max(real_neighbors) if real_neighbors else None
    if ai_similarity is None or real_similarity is None:
        return max(0, min(100, int(round(100.0 * len(ai_neighbors) / len(neighbors)))))
    vote_score = 100.0 * len(ai_neighbors) / len(neighbors)
    margin_score = _binary_similarity_score(ai_similarity, real_similarity)
    return max(0, min(100, int(round(0.45 * vote_score + 0.55 * margin_score))))


def _prototype_neighbors(
    vector: list[float],
    classes: dict[str, object],
    *,
    limit: int,
    exclude: tuple[str, int] | None = None,
) -> list[dict[str, object]]:
    neighbors: list[dict[str, object]] = []
    for label, payload in classes.items():
        if not isinstance(payload, dict):
            continue
        prototypes = payload.get("prototypes")
        if not isinstance(prototypes, list):
            continue
        for index, prototype in enumerate(prototypes):
            if exclude and exclude == (str(label), index):
                continue
            if not isinstance(prototype, dict) or not isinstance(prototype.get("vector"), list):
                continue
            prototype_vector = _float_list(prototype.get("vector"))
            neighbors.append({"label": str(label), "index": index, "similarity": _cosine(vector, prototype_vector)})
    neighbors.sort(key=lambda row: _profile_float(row, "similarity", 0.0), reverse=True)
    return neighbors[:limit]


def _detector_prototypes(label: str, vectors: list[list[float]], paths: list[str]) -> list[dict[str, object]]:
    prototypes = []
    for index, vector in enumerate(vectors[:DEFAULT_PROTOTYPES_PER_CLASS]):
        path = paths[index] if index < len(paths) else ""
        prototypes.append(
            {
                "id": f"{label}:{index}",
                "path_hash": _path_hash(path),
                "vector": [round(float(value), 8) for value in vector],
            }
        )
    return prototypes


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


def _path_hash(path: str) -> str:
    return hashlib.sha256(path.encode("utf-8", errors="replace")).hexdigest()[:16] if path else ""


def _ready_blockers(vectors_by_class: dict[str, list[list[float]]], *, min_class_count: int) -> list[str]:
    blockers = []
    for label in ("ai", "real"):
        count = len(vectors_by_class.get(label, []))
        if count < min_class_count:
            blockers.append(f"{label} has fewer than {min_class_count} image records")
    return blockers
