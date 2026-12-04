from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from .calibration import calibrate_threshold, quality_metrics, threshold_operating_points
from .calibration_v2 import bootstrap_confidence_intervals, build_conformal_abstention_policy
from .core import ClassificationResult, EvidenceSignal, RISK_LABELS, RiskBand, ScanItem, SourceConfidence, analyze_file
from .datasets import discover_dataset, is_positive_label, load_dataset_manifest
from .fusion_policy import build_fusion_policy, fusion_limitations, fusion_review_needed
from .fusion_types import FusionProfile
from .fusion_claims import build_fusion_claim_policy
from .json_types import float_value, int_value, object_value


DEFAULT_FUSION_PROFILE = FusionProfile(
    version="fusion-profile-v1",
    weights={"metadata": 0.25, "pixel": 0.20, "external_model": 0.25, "source": 0.10, "audio": 0.10, "video": 0.10},
    threshold=67,
)


def load_fusion_profile(path: Path | str | None) -> FusionProfile | None:
    if path is None:
        return None
    try:
        payload = object_value(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError):
        return None
    profile_payload = object_value(payload.get("profile"))
    if profile_payload:
        payload = profile_payload
    weights = object_value(payload.get("weights")) or DEFAULT_FUSION_PROFILE.weights
    return FusionProfile(
        version=str(payload.get("version", "fusion-profile-v1")),
        weights={str(key): float_value(value) for key, value in weights.items()},
        threshold=int_value(payload.get("threshold"), default=DEFAULT_FUSION_PROFILE.threshold),
        unknown_below=int_value(payload.get("unknown_below"), default=DEFAULT_FUSION_PROFILE.unknown_below),
    )


def write_fusion_profile(path: Path | str, profile: FusionProfile) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    _ = output.write_text(json.dumps(profile.to_json(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def calibrate_fusion_profile(
    root: Path | str,
    *,
    pixel_mode: str = "deep",
    model_path: Path | None = None,
    manifest_path: Path | None = None,
    target_false_positive_rate: float = 0.05,
    max_files: int | None = None,
    optimize_weights: bool = False,
) -> dict[str, object]:
    root_path = Path(root)
    summary, records = (
        load_dataset_manifest(manifest_path, root=root_path, max_files=max_files)
        if manifest_path
        else discover_dataset(root_path, max_files=max_files)
    )
    rows: list[dict[str, object]] = []
    scores: list[tuple[int, bool]] = []
    model_runtime_gaps: set[str] = set()
    for record in records:
        if record.label == "unknown":
            continue
        item = analyze_file(Path(record.path), root=root_path, pixel_mode=pixel_mode, model_path=model_path)
        if not item.result:
            continue
        model_analysis = item.result.model_analysis
        if model_path is not None and model_analysis and not model_analysis.available:
            model_runtime_gaps.add(model_analysis.failure_code or "unavailable")
        components = component_scores(item.result)
        positive = is_positive_label(record.label)
        rows.append({"path": item.path, "label": record.label, "positive": positive, "components": components})
    profile = _optimize_profile(rows, target_false_positive_rate=target_false_positive_rate) if optimize_weights else DEFAULT_FUSION_PROFILE
    for row in rows:
        components = _component_dict(row.get("components"))
        score = fused_score(components, profile)
        row["score"] = score
        scores.append((score, bool(row.get("positive"))))
    calibration = calibrate_threshold(scores, target_false_positive_rate=target_false_positive_rate)
    profile = replace(profile, threshold=calibration.threshold)
    confidence_intervals = bootstrap_confidence_intervals(scores, calibration.threshold) if scores else {"status": "no_scores"}
    manual_review = build_conformal_abstention_policy(
        confidence_intervals=confidence_intervals,
        model_runtime_gaps=sorted(model_runtime_gaps),
    )
    claim_policy = build_fusion_claim_policy(
        metrics=calibration.metrics,
        target_false_positive_rate=target_false_positive_rate,
        manual_review=manual_review,
    )
    return {
        "version": "fusion-calibration-v1",
        "dataset": summary.to_json(),
        "manifest_path": str(manifest_path) if manifest_path else "",
        "profile": profile.to_json(),
        "metrics": calibration.metrics,
        "threshold_operating_points": threshold_operating_points(scores),
        "confidence_intervals": confidence_intervals,
        "manual_review": manual_review,
        "claim_strength_policy": claim_policy,
        "component_coverage": _component_coverage(rows),
        "optimization": _fusion_metrics(scores, calibration.threshold),
        "rows": rows,
    }


def component_scores(result: ClassificationResult) -> dict[str, int]:
    metadata_score = sum(signal.weight for signal in result.signals if not _is_pixel_signal(signal) and not _is_model_signal(signal))
    pixel_score = result.pixel_analysis.score if result.pixel_analysis and result.pixel_analysis.available else 0
    model_score = result.model_analysis.score if result.model_analysis and result.model_analysis.available else 0
    source_score = {
        SourceConfidence.HIGH: 100,
        SourceConfidence.MEDIUM: 65,
        SourceConfidence.LOW: 35,
        SourceConfidence.UNKNOWN: 0,
    }[result.source_guess.confidence]
    audio_score = 0
    if result.audio_analysis:
        audio_score = max(0, min(100, int_value(result.audio_analysis.get("score"), default=0)))
    video_score = 0
    if result.video_metadata:
        video_score = max(0, min(100, int_value(result.video_metadata.get("deepfake_score"), default=0)))
    return {
        "metadata": max(0, min(100, metadata_score)),
        "pixel": max(0, min(100, pixel_score)),
        "external_model": max(0, min(100, model_score)),
        "source": source_score,
        "audio": audio_score,
        "video": video_score,
    }


def fused_score(components: dict[str, int], profile: FusionProfile) -> int:
    total_weight = sum(max(0.0, value) for value in profile.weights.values())
    if total_weight <= 0:
        return 0
    score = sum(float(components.get(name, 0)) * max(0.0, weight) for name, weight in profile.weights.items()) / total_weight
    return max(0, min(100, int(round(score))))


def apply_fusion_to_result(result: ClassificationResult, profile: FusionProfile) -> ClassificationResult:
    components = component_scores(result)
    score = fused_score(components, profile)
    policy = build_fusion_policy(result, components, score, profile)
    if score < profile.unknown_below and result.source_guess.confidence == SourceConfidence.UNKNOWN:
        band = RiskBand.UNKNOWN
    elif score >= profile.threshold:
        band = RiskBand.HIGH
    elif score >= max(35, profile.threshold // 2):
        band = RiskBand.MEDIUM
    else:
        band = RiskBand.LOW
    signal = EvidenceSignal("융합 점수", f"metadata={components['metadata']}, pixel={components['pixel']}, external={components['external_model']}, source={components['source']}, audio={components.get('audio', 0)}, video={components.get('video', 0)}", score)
    why_flagged = [name for name, value in sorted(components.items(), key=lambda x: x[1], reverse=True) if value >= 35][:3]
    explanation = dict(result.explanation)
    explanation["fusion_policy"] = policy
    explanation["fusion_why_flagged"] = why_flagged
    explanation["fusion_components"] = components
    review_needed = fusion_review_needed(policy)
    return replace(
        result,
        score=score,
        ai_score=score,
        band=band,
        band_label=RISK_LABELS[band],
        verdict="상충하는 증거가 있어 수동 검토가 필요합니다." if review_needed else _verdict(band),
        signals=[signal, *result.signals],
        limitations=[
            *result.limitations,
            *fusion_limitations(policy),
            "융합 점수는 로컬 보정 프로필 기반 우선순위 점수입니다.",
        ],
        content_class="review_needed" if review_needed else result.content_class,
        explanation=explanation,
    )


def apply_fusion_to_items(items: list[ScanItem], profile: FusionProfile | None) -> list[ScanItem]:
    if profile is None:
        return items
    fused: list[ScanItem] = []
    for item in items:
        if item.result:
            fused.append(replace(item, result=apply_fusion_to_result(item.result, profile)))
        else:
            fused.append(item)
    return fused


def _is_pixel_signal(signal: EvidenceSignal) -> bool:
    return signal.title.startswith("픽셀")


def _is_model_signal(signal: EvidenceSignal) -> bool:
    return signal.title.startswith("외부 모델")


def _verdict(band: RiskBand) -> str:
    return {
        RiskBand.UNKNOWN: "융합 점수에서 판단할 단서가 부족합니다.",
        RiskBand.HIGH: "융합 점수에서 의심 신호가 강합니다.",
        RiskBand.MEDIUM: "융합 점수에서 추가 확인이 필요합니다.",
        RiskBand.LOW: "융합 점수에서 뚜렷한 의심 신호는 적습니다.",
    }[band]


def _optimize_profile(rows: list[dict[str, object]], *, target_false_positive_rate: float) -> FusionProfile:
    candidates = [
        {"metadata": 0.35, "pixel": 0.25, "external_model": 0.30, "source": 0.10},
        {"metadata": 0.45, "pixel": 0.20, "external_model": 0.25, "source": 0.10},
        {"metadata": 0.20, "pixel": 0.45, "external_model": 0.25, "source": 0.10},
        {"metadata": 0.15, "pixel": 0.25, "external_model": 0.50, "source": 0.10},
        {"metadata": 0.20, "pixel": 0.30, "external_model": 0.30, "source": 0.20},
        {"metadata": 0.10, "pixel": 0.45, "external_model": 0.35, "source": 0.10},
    ]
    best_profile = DEFAULT_FUSION_PROFILE
    best_rank = (-1.0, -1.0, 1.0)
    for weights in candidates:
        profile = replace(DEFAULT_FUSION_PROFILE, weights=weights)
        score_pairs: list[tuple[int, bool]] = []
        for row in rows:
            components = _component_dict(row.get("components"))
            score_pairs.append((fused_score(components, profile), bool(row.get("positive"))))
        calibration = calibrate_threshold(score_pairs, target_false_positive_rate=target_false_positive_rate)
        metrics = quality_metrics(score_pairs, calibration.threshold)
        rank = (
            float(metrics.get("recall", 0.0) or 0.0),
            float(metrics.get("precision", 0.0) or 0.0),
            -float(metrics.get("false_positive_rate", 1.0) or 1.0),
        )
        if rank > best_rank:
            best_rank = rank
            best_profile = profile
    return best_profile


def _fusion_metrics(scores: list[tuple[int, bool]], threshold: int) -> dict[str, object]:
    return dict(quality_metrics(scores, threshold))


def _component_coverage(rows: list[dict[str, object]]) -> dict[str, object]:
    counts = {"metadata": 0, "pixel": 0, "external_model": 0, "source": 0}
    for row in rows:
        components = _component_dict(row.get("components"))
        for key in counts:
            if components.get(key, 0) > 0:
                counts[key] += 1
    total = len(rows)
    return {
        "rows": total,
        "nonzero_counts": counts,
        "nonzero_rates": {key: value / max(1, total) for key, value in counts.items()},
    }


def _component_dict(value: object) -> dict[str, int]:
    return {key: int_value(item) for key, item in object_value(value).items()}
