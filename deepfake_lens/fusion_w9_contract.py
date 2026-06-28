from __future__ import annotations

from typing import Final

from .core import ClassificationResult
from .json_types import JsonObject

W9_VERDICT_BANDS: Final = (
    "unsupported",
    "inconclusive",
    "suspicious",
    "likely manipulated or synthetic",
    "positive provenance signal",
)
LANES: Final = ("image", "video_visual", "audio", "metadata", "timeline", "provenance", "watermark", "source_hint")
REQUIRED_MODEL_LANES: Final = ("image", "video_visual", "audio")
CLAIM_RANK: Final = {"L0": 0, "L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}


def build_w9_fusion_contract(
    result: ClassificationResult,
    components: dict[str, int],
    *,
    fused_score: int,
    threshold: int,
    conflicts: list[str],
) -> JsonObject:
    lane_rows = _lane_rows(result, components, threshold=threshold)
    weakest_gate = _weakest_required_gate(lane_rows)
    capped_level = _min_claim_level(_model_claim_level(fused_score, threshold), weakest_gate)
    return {
        "version": "deepfake-lens-w9-fusion-contract-v1",
        "vocabulary": list(W9_VERDICT_BANDS),
        "case_verdict_band": _case_verdict_band(result, components, fused_score, threshold, conflicts, capped_level),
        "review_needed": bool(conflicts),
        "conflicts": list(conflicts),
        "conflict_explanation": _conflict_explanation(conflicts),
        "weakest_required_modality_gate": weakest_gate,
        "capped_claim_level": capped_level,
        "lane_results": lane_rows,
        "why_not_stronger": _why_not_stronger(weakest_gate, conflicts, lane_rows),
    }


def w9_limitations(contract: JsonObject) -> list[str]:
    limitations = ["missing_metadata_provenance_or_watermark_is_neutral"]
    if str(contract.get("capped_claim_level", "")) == str(contract.get("weakest_required_modality_gate", "")):
        limitations.append("weakest_required_modality_gate_cap")
    if bool(contract.get("review_needed")):
        limitations.append("w9_conflicting_lanes_require_review")
    return limitations


def _lane_rows(result: ClassificationResult, components: dict[str, int], *, threshold: int) -> list[JsonObject]:
    return [
        _image_lane(result, components, threshold),
        _simple_lane("video_visual", "missing", "missing", "L1", "not_available", "not_available", ["no video visual gate evidence available"]),
        _audio_lane(result),
        _metadata_lane(components),
        _timeline_lane(result),
        _provenance_lane(result),
        _watermark_lane(result),
        _source_lane(result, components),
    ]


def _image_lane(result: ClassificationResult, components: dict[str, int], threshold: int) -> JsonObject:
    score = max(components.get("pixel", 0), components.get("external_model", 0))
    if score <= 0:
        return _simple_lane("image", "missing", "missing", "L1", threshold, "not_available", ["image model evidence missing"])
    confidence = result.model_analysis.confidence if result.model_analysis else "not_available"
    return _simple_lane("image", "present", "pixel_or_passive_model", "L3" if score >= threshold else "L2", threshold, confidence, ["bounded by calibration and required modality gates"])


def _audio_lane(result: ClassificationResult) -> JsonObject:
    if not result.audio_analysis:
        return _simple_lane("audio", "missing", "missing", "L1", "not_available", "not_available", ["audio gate evidence missing"])
    return _simple_lane("audio", "present", "audio_model_signal", "L2", "audio_threshold", "not_available", ["audio evidence remains separate from pixel evidence"])


def _metadata_lane(components: dict[str, int]) -> JsonObject:
    score = components.get("metadata", 0)
    if score <= 0:
        return _optional_missing("metadata", "metadata missing does not reduce suspicion")
    return _simple_lane("metadata", "present", "metadata_hint", "L2", "metadata_weight", "not_applicable", ["metadata is contextual and not authenticity proof"])


def _timeline_lane(result: ClassificationResult) -> JsonObject:
    if not result.timeline_consistency:
        return _simple_lane("timeline", "missing", "missing", "L1", "not_available", "not_available", ["timeline gate evidence missing"])
    return _simple_lane("timeline", "present", "timeline_consistency", "L2", "timeline_rules", "not_available", ["timeline evidence is contextual"])


def _provenance_lane(result: ClassificationResult) -> JsonObject:
    status = str(result.content_provenance.get("status", "missing")) if result.content_provenance else "missing"
    report_state = str(result.content_provenance.get("report_state", "")) if result.content_provenance else ""
    if status == "verified":
        return _simple_lane("provenance", "present", "positive_provenance_signal", "L5", "verifier_signature", "not_applicable", ["provenance supports origin history and does not override pixel/audio model evidence"])
    if report_state == "provenance_verifier_unavailable":
        return _simple_lane("provenance", "missing", "verifier_unavailable", "none", "not_available", "not_available", ["unavailable verifier is neutral, not negative evidence"])
    return _optional_missing("provenance", "missing provenance does not establish authenticity")


def _watermark_lane(result: ClassificationResult) -> JsonObject:
    watermark = result.content_provenance.get("watermark") if result.content_provenance else ""
    if watermark:
        return _simple_lane("watermark", "present", "positive_provenance_signal", "L5", "watermark_verifier", "not_applicable", ["watermark supports origin history only"])
    return _optional_missing("watermark", "missing watermark is neutral")


def _source_lane(result: ClassificationResult, components: dict[str, int]) -> JsonObject:
    score = components.get("source", 0)
    if score <= 0:
        return _simple_lane("source_hint", "missing", "missing", "L0", "not_available", "not_available", ["source hint unavailable or abstained"])
    return _simple_lane("source_hint", "present", "source_hint", "L2", "source_threshold", result.source_guess.confidence.value, ["source hints cannot name an exact generator without open-set gates"])


def _optional_missing(lane: str, limitation: str) -> JsonObject:
    row = _simple_lane(lane, "missing", "missing", "none", "not_available", "not_available", [limitation])
    row["effect_on_suspicion"] = "neutral"
    return row


def _simple_lane(
    lane: str,
    status: str,
    evidence_class: str,
    gate: str,
    threshold: int | str,
    confidence_interval: str,
    limitations: list[str],
) -> JsonObject:
    return {
        "lane": lane,
        "status": status,
        "evidence_class": evidence_class,
        "gate": gate,
        "threshold": threshold,
        "confidence_interval": confidence_interval,
        "limitations": limitations,
        "effect_on_suspicion": "neutral" if status == "missing" else "bounded_support",
    }


def _weakest_required_gate(lane_rows: list[JsonObject]) -> str:
    gates = [str(row.get("gate", "L0")) for row in lane_rows if str(row.get("lane", "")) in REQUIRED_MODEL_LANES]
    return min(gates, key=lambda gate: CLAIM_RANK.get(gate, 0), default="L0")


def _model_claim_level(fused_score: int, threshold: int) -> str:
    if fused_score >= threshold:
        return "L3"
    if fused_score >= max(35, threshold // 2):
        return "L2"
    return "L1"


def _min_claim_level(left: str, right: str) -> str:
    return left if CLAIM_RANK.get(left, 0) <= CLAIM_RANK.get(right, 0) else right


def _case_verdict_band(
    result: ClassificationResult,
    components: dict[str, int],
    fused_score: int,
    threshold: int,
    conflicts: list[str],
    capped_level: str,
) -> str:
    if _verified_provenance(result):
        return "positive provenance signal"
    strongest_model_score = max(components.get("pixel", 0), components.get("external_model", 0))
    if capped_level in {"L0", "L1"} and strongest_model_score >= threshold:
        return "suspicious"
    if conflicts:
        return "inconclusive"
    if fused_score >= threshold:
        return "likely manipulated or synthetic"
    if fused_score >= max(35, threshold // 2):
        return "suspicious"
    return "inconclusive"


def _verified_provenance(result: ClassificationResult) -> bool:
    return result.content_provenance.get("status") == "verified"


def _conflict_explanation(conflicts: list[str]) -> str:
    if not conflicts:
        return "no lane conflict detected"
    return f"conflicting lanes require review_needed: {', '.join(conflicts)}"


def _why_not_stronger(weakest_gate: str, conflicts: list[str], lane_rows: list[JsonObject]) -> list[str]:
    reasons = [f"weakest required modality gate is {weakest_gate}"]
    if conflicts:
        reasons.append("conflicting lanes prevent a stronger case-level verdict")
    missing_required = [str(row.get("lane", "")) for row in lane_rows if str(row.get("lane", "")) in REQUIRED_MODEL_LANES and str(row.get("status", "")) == "missing"]
    if missing_required:
        reasons.append(f"missing required model lanes: {', '.join(missing_required)}")
    reasons.append("provenance and watermark evidence remain separate from pixel/audio model evidence")
    return reasons
