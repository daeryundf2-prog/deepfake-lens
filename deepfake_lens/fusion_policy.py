from __future__ import annotations

from typing import cast

from .core import ClassificationResult, SourceConfidence
from .fusion_types import FusionProfile
from .fusion_w9_contract import build_w9_fusion_contract, w9_limitations


def build_fusion_policy(
    result: ClassificationResult,
    components: dict[str, int],
    fused_score: int,
    profile: FusionProfile,
) -> dict[str, object]:
    contributions = _weighted_contributions(components, profile)
    signals = [
        *_provenance_signals(result),
        *_metadata_signals(result, components, contributions),
        *_passive_model_signals(result, components, contributions),
        *_pixel_signals(result, components, contributions),
        *_source_signals(result, components, contributions),
        {
            "category": "calibration",
            "value": profile.threshold,
            "contribution": 0,
            "claim_ceiling": "L3",
            "detail": f"fusion threshold={profile.threshold}, fused_score={fused_score}",
        },
    ]
    conflicts = _conflicts(result, components)
    w9_contract = build_w9_fusion_contract(result, components, fused_score=fused_score, threshold=profile.threshold, conflicts=conflicts)
    limitations = [*_limitations(result, components, conflicts), *w9_limitations(w9_contract)]
    return {
        "version": "fusion-policy-v1",
        "status": _status(result, conflicts),
        "review_needed": bool(conflicts),
        "overall_claim_ceiling": _claim_ceiling(result, conflicts),
        "fused_score": fused_score,
        "threshold": profile.threshold,
        "unknown_below": profile.unknown_below,
        "signals": signals,
        "conflicts": conflicts,
        "limitations": limitations,
        "w9_contract": w9_contract,
    }


def fusion_review_needed(policy: dict[str, object]) -> bool:
    return bool(policy.get("review_needed"))


def fusion_limitations(policy: dict[str, object]) -> list[str]:
    values = policy.get("limitations")
    if not isinstance(values, list):
        return []
    typed_values = cast(list[object], values)
    limitations: list[str] = []
    for value in typed_values:
        if isinstance(value, str):
            limitations.append(value)
    return limitations


def _weighted_contributions(components: dict[str, int], profile: FusionProfile) -> dict[str, int]:
    total_weight = sum(max(0.0, weight) for weight in profile.weights.values())
    if total_weight <= 0:
        return {}
    return {
        name: max(
            0,
            min(100, int(round(float(components.get(name, 0)) * max(0.0, weight) / total_weight))),
        )
        for name, weight in profile.weights.items()
    }


def _provenance_signals(result: ClassificationResult) -> list[dict[str, object]]:
    provenance = result.content_provenance
    status = str(provenance.get("status", "missing")) if provenance else "missing"
    report_state = str(provenance.get("report_state", "")) if provenance else ""
    if status == "missing" and report_state != "provenance_verifier_unavailable":
        return []
    verified = _is_verified_provenance(result)
    synthetic = bool(provenance.get("synthetic_media_likely")) if provenance else False
    value = report_state or status
    return [
        {
            "category": "provenance",
            "value": value,
            "contribution": 0,
            "claim_ceiling": "L5" if verified else "none" if report_state == "provenance_verifier_unavailable" else "L2",
            "detail": "official verifier positive" if verified else f"provenance status={status}",
            "synthetic_media_likely": synthetic,
        }
    ]


def _metadata_signals(
    result: ClassificationResult,
    components: dict[str, int],
    contributions: dict[str, int],
) -> list[dict[str, object]]:
    has_real_camera_metadata = _has_real_camera_metadata(result)
    metadata_score = max(
        components.get("metadata", 0),
        components.get("source", 0) if has_real_camera_metadata else 0,
    )
    if metadata_score <= 0 and not has_real_camera_metadata:
        return []
    return [
        {
            "category": "metadata",
            "value": metadata_score,
            "contribution": contributions.get("metadata", 0),
            "claim_ceiling": "L2",
            "detail": result.source_guess.reasons[0] if result.source_guess.reasons else result.source_guess.label,
        }
    ]


def _passive_model_signals(
    result: ClassificationResult,
    components: dict[str, int],
    contributions: dict[str, int],
) -> list[dict[str, object]]:
    score = components.get("external_model", 0)
    if score <= 0:
        return []
    claim_ceiling = "L3" if score >= 65 else "L2"
    detail = result.model_analysis.detail if result.model_analysis else "external model score"
    return [
        {
            "category": "passive_model",
            "value": score,
            "contribution": contributions.get("external_model", 0),
            "claim_ceiling": claim_ceiling,
            "detail": detail,
        }
    ]


def _pixel_signals(
    result: ClassificationResult,
    components: dict[str, int],
    contributions: dict[str, int],
) -> list[dict[str, object]]:
    score = components.get("pixel", 0)
    if score <= 0:
        return []
    detail = result.pixel_analysis.model if result.pixel_analysis else "pixel analysis"
    return [
        {
            "category": "pixel",
            "value": score,
            "contribution": contributions.get("pixel", 0),
            "claim_ceiling": "L3" if score >= 65 else "L2",
            "detail": detail,
        }
    ]


def _source_signals(
    result: ClassificationResult,
    components: dict[str, int],
    contributions: dict[str, int],
) -> list[dict[str, object]]:
    score = components.get("source", 0)
    if score <= 0 or _has_real_camera_metadata(result):
        return []
    return [
        {
            "category": "source_attribution",
            "value": score,
            "contribution": contributions.get("source", 0),
            "claim_ceiling": "L2",
            "detail": result.source_guess.label,
        }
    ]


def _conflicts(result: ClassificationResult, components: dict[str, int]) -> list[str]:
    conflicts: list[str] = []
    passive_high = max(components.get("external_model", 0), components.get("pixel", 0)) >= 82
    if passive_high and _has_real_camera_metadata(result):
        conflicts.append("conflict_passive_model_vs_real_camera_metadata")
    if passive_high and _is_verified_provenance(result) and not _provenance_synthetic_likely(result):
        conflicts.append("conflict_passive_model_vs_verified_non_synthetic_provenance")
    return conflicts


def _limitations(result: ClassificationResult, components: dict[str, int], conflicts: list[str]) -> list[str]:
    limitations: list[str] = []
    if conflicts:
        limitations.append("conflicting_evidence_requires_review")
    if _is_verified_provenance(result) and components.get("external_model", 0) < 35:
        limitations.append("passive_model_uncertain")
    provenance_state = str(result.content_provenance.get("report_state", "")) if result.content_provenance else ""
    provenance_status = str(result.content_provenance.get("status", "missing")) if result.content_provenance else "missing"
    if not result.content_provenance or provenance_status == "missing":
        limitations.append("missing_metadata_is_not_proof")
    if provenance_state == "provenance_verifier_unavailable":
        limitations.append("provenance_verifier_unavailable_not_negative_proof")
    return limitations


def _status(result: ClassificationResult, conflicts: list[str]) -> str:
    if conflicts:
        return "conflict"
    if _is_verified_provenance(result):
        return "verified_provenance"
    return "fused"


def _claim_ceiling(result: ClassificationResult, conflicts: list[str]) -> str:
    if conflicts:
        return "L2"
    if _is_verified_provenance(result):
        return "L5"
    return "L3"


def _is_verified_provenance(result: ClassificationResult) -> bool:
    report_state = result.content_provenance.get("report_state")
    if report_state:
        return result.content_provenance.get("status") == "verified" and report_state == "provenance_verified"
    return result.content_provenance.get("status") == "verified"


def _provenance_synthetic_likely(result: ClassificationResult) -> bool:
    return bool(result.content_provenance.get("synthetic_media_likely"))


def _has_real_camera_metadata(result: ClassificationResult) -> bool:
    guess = result.source_guess
    haystack = " ".join([guess.key, guess.family, guess.label, *guess.reasons]).lower()
    has_camera_marker = "real-camera" in haystack or "real camera" in haystack or "camera" in haystack
    return guess.confidence in {SourceConfidence.MEDIUM, SourceConfidence.HIGH} and has_camera_marker
