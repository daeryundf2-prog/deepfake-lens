from __future__ import annotations

from .core_models import ClassificationResult, EvidenceSignal, RISK_LABELS, RiskBand, ScanItem, SourceConfidence, SourceGuess
from .json_types import float_value, int_value, object_rows, object_value, string_list
from .model_adapter import ExternalModelAnalysis
from .pixel import PixelAnalysis, PixelExpertResult


def _scan_item_from_json(data: dict[str, object]) -> ScanItem:
    result_data = data.get("result")
    result = _classification_result_from_json(result_data) if isinstance(result_data, dict) else None
    return ScanItem(
        str(data.get("path", "")),
        str(data.get("name", "")),
        str(data.get("kind", "unknown")),
        str(data.get("status", "failed")),
        int_value(data.get("size_bytes")),
        result,
        str(data.get("error")) if data.get("error") is not None else None,
        str(data.get("duplicate_of")) if data.get("duplicate_of") is not None else None,
        str(data.get("resume_status", "")),
    )


def _classification_result_from_json(data: dict[str, object]) -> ClassificationResult:
    source_data = object_value(data.get("source_guess"))
    source_guess = SourceGuess(
        str(source_data.get("label", "출처 단서 없음")),
        SourceConfidence(str(source_data.get("confidence", SourceConfidence.UNKNOWN.value))),
        string_list(source_data.get("reasons")),
        str(source_data.get("key", "")),
        str(source_data.get("family", "")),
        string_list(source_data.get("response")),
    )
    pixel_data = object_value(data.get("pixel_analysis"))
    model_data = object_value(data.get("model_analysis"))
    score = int_value(data.get("score"))
    return ClassificationResult(
        score=score,
        band=RiskBand(str(data.get("band", RiskBand.UNKNOWN.value))),
        band_label=str(data.get("band_label", RISK_LABELS[RiskBand.UNKNOWN])),
        verdict=str(data.get("verdict", "")),
        signals=[EvidenceSignal(str(item.get("title", "")), str(item.get("detail", "")), int_value(item.get("weight"))) for item in object_rows(data.get("signals"))],
        limitations=string_list(data.get("limitations")),
        source_guess=source_guess,
        next_checks=string_list(data.get("next_checks")),
        pixel_analysis=_pixel_analysis_from_json(pixel_data) if pixel_data else None,
        model_analysis=_model_analysis_from_json(model_data) if model_data else None,
        ai_score=int_value(data.get("ai_score"), default=score),
        source_attribution_label=str(data.get("source_attribution_label", source_guess.label)),
        content_class=str(data.get("content_class", "unknown")),
        content_provenance=object_value(data.get("content_provenance")),
        explanation=object_value(data.get("explanation")),
        file_integrity=object_value(data.get("file_integrity")),
        timeline_consistency=object_value(data.get("timeline_consistency")),
        software_traces=object_value(data.get("software_traces")),
        video_metadata=object_value(data.get("video_metadata")),
        evidence_panel=object_value(data.get("evidence_panel")),
        audio_analysis=object_value(data.get("audio_analysis")),
    )


def _pixel_analysis_from_json(data: dict[str, object]) -> PixelAnalysis:
    experts = [
        PixelExpertResult(
            name=str(item.get("name", "")),
            family=str(item.get("family", "")),
            score=int_value(item.get("score")),
            weight=float_value(item.get("weight")),
            available=bool(item.get("available", False)),
            detail=str(item.get("detail", "")),
            reference=str(item.get("reference", "")),
            implementation=str(item.get("implementation", "local")),
        )
        for item in object_rows(data.get("experts"))
    ]
    return PixelAnalysis(
        mode=str(data.get("mode", "off")),
        available=bool(data.get("available", False)),
        score=int_value(data.get("score")),
        confidence=str(data.get("confidence", "unknown")),
        model=str(data.get("model", "")),
        experts=experts,
        signals=string_list(data.get("signals")),
        limitations=string_list(data.get("limitations")),
        fusion=str(data.get("fusion", "weighted_mean")),
        evidence_chain=string_list(data.get("evidence_chain")),
        implemented_references=string_list(data.get("implemented_references")),
        tile_map=[_numeric_tile_row(item) for item in object_rows(data.get("tile_map"))],
        heatmap_path=str(data.get("heatmap_path")) if data.get("heatmap_path") else None,
    )


def _model_analysis_from_json(data: dict[str, object]) -> ExternalModelAnalysis:
    return ExternalModelAnalysis(
        available=bool(data.get("available", False)),
        score=int_value(data.get("score")),
        confidence=str(data.get("confidence", "unknown")),
        model=str(data.get("model", "")),
        detail=str(data.get("detail", "")),
        limitations=string_list(data.get("limitations")),
        failure_code=str(data.get("failure_code", "")),
        claim_ceiling=str(data.get("claim_ceiling", "")),
        source_attribution=str(data.get("source_attribution", "")),
        source_confidence=float_value(data.get("source_confidence")) if isinstance(data.get("source_confidence"), (int, float)) else None,
        source_scores={str(key): float_value(value) for key, value in object_value(data.get("source_scores")).items()},
        source_top_matches=object_rows(data.get("source_top_matches")),
        source_prototype_matches=object_rows(data.get("source_prototype_matches")),
        source_unknown_reason=str(data.get("source_unknown_reason", "")),
    )


def _numeric_tile_row(row: dict[str, object]) -> dict[str, int | float]:
    return {str(key): value for key, value in row.items() if isinstance(value, int | float)}
