from __future__ import annotations

from .core_models import ClassificationResult, EvidenceSignal, RISK_LABELS, RiskBand, SourceConfidence, SourceGuess
from .forensics import build_evidence_panel
from .json_types import int_value, object_rows, string_list
from .model_adapter import ExternalModelAnalysis
from .pixel import PixelAnalysis


def _build_result(
    signals: list[EvidenceSignal],
    *,
    subject: str,
    source_guess: SourceGuess,
    limitations: list[str],
    force_unknown: bool = False,
    pixel_analysis: PixelAnalysis | None = None,
    model_analysis: ExternalModelAnalysis | None = None,
    content_provenance: dict[str, object] | None = None,
    file_integrity: dict[str, object] | None = None,
    timeline_consistency: dict[str, object] | None = None,
    software_traces: dict[str, object] | None = None,
    video_metadata: dict[str, object] | None = None,
    audio_analysis: dict[str, object] | None = None,
) -> ClassificationResult:
    sorted_signals = sorted(signals, key=lambda signal: signal.weight, reverse=True)
    score = min(100, sum(signal.weight for signal in sorted_signals))
    if force_unknown:
        band = RiskBand.UNKNOWN
    elif score >= 67:
        band = RiskBand.HIGH
    elif score >= 35:
        band = RiskBand.MEDIUM
    else:
        band = RiskBand.LOW

    verdict = {
        RiskBand.UNKNOWN: f"{subject}에서 판단할 단서가 부족합니다.",
        RiskBand.HIGH: f"{subject}에서 의심 신호가 강합니다.",
        RiskBand.MEDIUM: f"{subject}에서 몇 가지 의심 신호가 보여 추가 확인이 필요합니다.",
        RiskBand.LOW: f"{subject}에서 뚜렷한 의심 신호는 적습니다.",
    }[band]
    if subject == "사진":
        base_next_checks = ["원본 파일을 확보해 메타데이터를 확인하세요.", "역이미지 검색이나 원본 촬영본을 비교하세요.", "게시 계정의 반복 패턴과 업로드 맥락을 함께 보세요."]
    elif subject == "영상":
        base_next_checks = ["ffmpeg로 프레임을 추출해 프레임별 pixel/model scan을 실행하세요.", "원본 업로드본과 재인코딩본의 컨테이너/시간 정보를 비교하세요.", "얼굴/립싱크/오디오 단서는 별도 영상 포렌식 모델로 교차검증하세요."]
    elif subject == "음성":
        base_next_checks = ["원본 WAV/무손실 파일을 확보해 재인코딩 영향을 줄이세요.", "ASVspoof/MLAAD/WaveFake 같은 held-out 음성 데이터로 threshold를 보정하세요.", "통화/스피커 재녹음 가능성이 있으면 replay/channel robustness 테스트를 실행하세요."]
    else:
        base_next_checks = ["작성자의 초안이나 편집 이력을 확인하세요.", "짧은 문단보다 전체 글의 맥락을 함께 보세요.", "특정 AI 도구명이 직접 언급되었는지 확인하세요."]
    next_checks = _dedupe_text([*source_guess.response[:3], *base_next_checks])
    source_label = model_analysis.source_attribution if model_analysis and model_analysis.source_attribution else source_guess.label
    content_class = _content_class(score, band, source_guess=source_guess, model_analysis=model_analysis)
    explanation = _explanation_sections(
        sorted_signals,
        source_guess=source_guess,
        limitations=limitations,
        next_checks=next_checks,
        pixel_analysis=pixel_analysis,
        model_analysis=model_analysis,
        content_provenance=content_provenance or {},
        file_integrity=file_integrity or {},
        timeline_consistency=timeline_consistency or {},
        software_traces=software_traces or {},
        video_metadata=video_metadata or {},
        audio_analysis=audio_analysis or {},
    )
    evidence_panel = build_evidence_panel(
        score=score,
        band=band.value,
        signals=[_signal_to_json(signal) for signal in sorted_signals],
        content_provenance=content_provenance or {},
        file_integrity=file_integrity or {},
        timeline_consistency=timeline_consistency or {},
        software_traces=software_traces or {},
        video_metadata=video_metadata,
    )
    return ClassificationResult(
        score=score,
        band=band,
        band_label=RISK_LABELS[band],
        verdict=verdict,
        signals=sorted_signals,
        limitations=limitations,
        source_guess=source_guess,
        next_checks=next_checks,
        pixel_analysis=pixel_analysis,
        model_analysis=model_analysis,
        ai_score=score,
        source_attribution_label=source_label,
        content_class=content_class,
        content_provenance=content_provenance or {},
        explanation=explanation,
        file_integrity=file_integrity or {},
        timeline_consistency=timeline_consistency or {},
        software_traces=software_traces or {},
        video_metadata=video_metadata or {},
        evidence_panel=evidence_panel,
        audio_analysis=audio_analysis or {},
    )


def _explanation_sections(
    signals: list[EvidenceSignal],
    *,
    source_guess: SourceGuess,
    limitations: list[str],
    next_checks: list[str],
    pixel_analysis: PixelAnalysis | None,
    model_analysis: ExternalModelAnalysis | None,
    content_provenance: dict[str, object],
    file_integrity: dict[str, object],
    timeline_consistency: dict[str, object],
    software_traces: dict[str, object],
    video_metadata: dict[str, object],
    audio_analysis: dict[str, object],
) -> dict[str, object]:
    provenance_titles = ("메타데이터", "provenance", "Content Credentials", "SynthID", "생성 도구")
    provenance_signals = [signal for signal in signals if any(token.lower() in signal.title.lower() for token in provenance_titles)]
    pixel_signals = [signal for signal in signals if "픽셀" in signal.title]
    model_signals = [signal for signal in signals if "외부 모델" in signal.title]
    audio_signals = [signal for signal in signals if "음성" in signal.title]
    return {
        "version": "evidence-explanation-v1",
        "provenance": {
            "confidence": source_guess.confidence.value,
            "source_guess": source_guess.label,
            "content_provenance_status": str(content_provenance.get("status", "missing")) if content_provenance else "missing",
            "signals": [_signal_to_json(signal) for signal in provenance_signals],
            "limitations": [item for item in limitations if "메타데이터" in item or "provenance" in item.lower() or "C2PA" in item or "SynthID" in item],
            "next_checks": next_checks[:2],
        },
        "pixel_forensic": {
            "available": bool(pixel_analysis and pixel_analysis.available),
            "confidence": pixel_analysis.confidence if pixel_analysis else "unavailable",
            "score": pixel_analysis.score if pixel_analysis else 0,
            "signals": [_signal_to_json(signal) for signal in pixel_signals],
            "limitations": pixel_analysis.limitations if pixel_analysis else ["Pixel forensic analysis was not run."],
            "next_checks": ["Run with --pixel deep and review heatmaps/tiles for localized artifacts."],
        },
        "model_inference": {
            "available": bool(model_analysis and model_analysis.available),
            "confidence": model_analysis.confidence if model_analysis else "unavailable",
            "score": model_analysis.score if model_analysis else 0,
            "source_attribution": model_analysis.source_attribution if model_analysis else "",
            "failure_code": model_analysis.failure_code if model_analysis else "",
            "claim_ceiling": model_analysis.claim_ceiling if model_analysis else "unsupported",
            "signals": [_signal_to_json(signal) for signal in model_signals],
            "limitations": model_analysis.limitations if model_analysis else ["No external model profile was provided."],
            "next_checks": ["Validate model profile readiness and held-out benchmark results before claims."],
        },
        "audio_forensic": {
            "available": bool(audio_analysis),
            "score": int_value(audio_analysis.get("score")) if audio_analysis else 0,
            "top_segments": object_rows(audio_analysis.get("top_segments"))[:5] if audio_analysis else [],
            "signals": [_signal_to_json(signal) for signal in audio_signals],
            "limitations": string_list(audio_analysis.get("limitations")) if audio_analysis else ["Audio analysis was not run."],
            "next_checks": ["Run audio eval against ASVspoof/MLAAD/WaveFake before strong deployment claims."],
        },
        "forensic_integrity": {
            "sha256": str(file_integrity.get("sha256", "")),
            "timeline_status": str(timeline_consistency.get("status", "unknown")),
            "timeline_issues": timeline_consistency.get("issues", []),
            "software_traces": software_traces.get("traces", []),
            "video_metadata_available": bool(video_metadata.get("available")) if video_metadata else False,
            "limitations": [
                "Hash/timeline/software traces are supporting forensic context, not standalone proof of AI generation.",
            ],
        },
    }


def _signal_to_json(signal: EvidenceSignal) -> dict[str, object]:
    return {"title": signal.title, "detail": signal.detail, "weight": signal.weight}


def _content_provenance_signal(content_provenance: dict[str, object] | None) -> EvidenceSignal | None:
    if not content_provenance:
        return None
    status = str(content_provenance.get("status", "missing"))
    canonical_status = str(content_provenance.get("canonical_status", ""))
    report_state = str(content_provenance.get("report_state", ""))
    provenance_type = str(content_provenance.get("provenance_type", "none"))
    synthetic = bool(content_provenance.get("synthetic_media_likely"))
    verified = status == "verified" and report_state in {"", "provenance_verified"}
    if canonical_status == "missing" or status == "missing":
        return None
    if canonical_status == "verified_synthetic" or (verified and synthetic):
        return EvidenceSignal("검증된 생성 provenance", f"{provenance_type} 공식 verifier 산출물이 생성 provenance를 가리킵니다. 점수는 provenance lane에서만 사용합니다.", 0)
    if canonical_status == "verified_camera_or_edit_history" or verified:
        return EvidenceSignal("검증된 provenance", f"{provenance_type} 공식 verifier 산출물이 있습니다. 생성 여부 단정 신호로만 쓰지 않습니다.", 0)
    if canonical_status == "conflict" or status == "tampered":
        return EvidenceSignal("provenance 변조/검증 실패", "C2PA/Content Credentials sidecar가 tampered 또는 invalid 상태를 보고합니다.", 18)
    if status == "stripped":
        return EvidenceSignal("provenance 제거 의심", "sidecar가 provenance stripped 상태를 보고합니다.", 14)
    if provenance_type == "synthid":
        return EvidenceSignal("SynthID 단서", "SynthID 메타데이터 단서가 있으나 공식 watermark verification은 수행하지 않았습니다.", 18)
    if synthetic:
        return EvidenceSignal("Content Credentials 생성 단서", "Content Credentials/C2PA 단서가 생성 도구 맥락을 포함합니다.", 22)
    return EvidenceSignal("Content Credentials 단서", "Content Credentials/C2PA 단서가 있으나 생성 여부는 별도 확인이 필요합니다.", 0)


def _content_class(score: int, band: RiskBand, *, source_guess: SourceGuess, model_analysis: ExternalModelAnalysis | None) -> str:
    if model_analysis and model_analysis.available and model_analysis.source_attribution and model_analysis.score >= 65:
        return "ai_generated"
    if source_guess.confidence in {SourceConfidence.MEDIUM, SourceConfidence.HIGH} and "추정" in source_guess.label:
        return "ai_generated"
    if score >= 67 or band == RiskBand.HIGH:
        return "ai_generated"
    if 35 <= score < 67:
        return "edited_or_review"
    if band == RiskBand.LOW:
        return "camera_or_human_likely"
    return "unknown"


def _pixel_evidence_signal(pixel_analysis: PixelAnalysis | None) -> EvidenceSignal | None:
    if not pixel_analysis or not pixel_analysis.available:
        return None
    if pixel_analysis.score >= 82:
        weight = 74
        title = "픽셀 앙상블 강한 의심"
    elif pixel_analysis.score >= 68:
        weight = 67
        title = "픽셀 앙상블 의심"
    elif pixel_analysis.score >= 48:
        weight = 42
        title = "픽셀 앙상블 약한 의심"
    elif pixel_analysis.score >= 32:
        weight = 18
        title = "픽셀 통계 확인 필요"
    else:
        return None

    top_details = pixel_analysis.signals[:2] or ["일부 픽셀 전문가 모델에서 약한 이상 신호가 있습니다."]
    detail = f"{pixel_analysis.model} score={pixel_analysis.score}, confidence={pixel_analysis.confidence}. " + " / ".join(top_details)
    return EvidenceSignal(title, detail, weight)


def _model_evidence_signal(model_analysis: ExternalModelAnalysis | None) -> EvidenceSignal | None:
    if not model_analysis or not model_analysis.available:
        return None
    score = max(0, min(100, int(model_analysis.score)))
    if score >= 82:
        title = "외부 모델 강한 의심"
    elif score >= 65:
        title = "외부 모델 의심"
    else:
        return None
    return EvidenceSignal(title, f"{model_analysis.model}: {model_analysis.detail}", score)


def _dedupe_text(items: list[str]) -> list[str]:
    seen = set()
    deduped = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        deduped.append(item)
    return deduped
