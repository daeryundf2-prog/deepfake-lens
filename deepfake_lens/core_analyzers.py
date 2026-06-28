from __future__ import annotations

from .core_models import ClassificationResult, EvidenceSignal, SourceConfidence, SourceGuess
from .core_result import _build_result, _content_provenance_signal, _model_evidence_signal, _pixel_evidence_signal
from .core_sources import _audio_source_guess, _direct_tool_guess, guess_image_source
from .forensics import forensic_signal_weights
from .json_types import int_value, object_value, string_list
from .model_adapter import ExternalModelAnalysis
from .pixel import PixelAnalysis


def analyze_image_metadata(
    metadata: dict[str, str],
    *,
    dimensions: tuple[int, int] | None = None,
    pixel_analysis: PixelAnalysis | None = None,
    model_analysis: ExternalModelAnalysis | None = None,
    ocr_text_analysis: ClassificationResult | None = None,
    content_provenance: dict[str, object] | None = None,
    file_integrity: dict[str, object] | None = None,
    timeline_consistency: dict[str, object] | None = None,
    software_traces: dict[str, object] | None = None,
) -> ClassificationResult:
    signals: list[EvidenceSignal] = []
    source_guess = guess_image_source(metadata)
    if source_guess.confidence in {SourceConfidence.MEDIUM, SourceConfidence.HIGH}:
        signals.append(
            EvidenceSignal(
                "생성 도구 메타데이터",
                source_guess.reasons[0] if source_guess.reasons else "생성 도구 단서가 발견되었습니다.",
                67 if source_guess.confidence == SourceConfidence.HIGH else 36,
            )
        )

    if dimensions:
        width, height = dimensions
        if width == height and width >= 512 and width % 64 == 0:
            signals.append(EvidenceSignal("생성 모델에 흔한 정사각 해상도", f"{width}x{height} 해상도는 생성 이미지 워크플로에서 자주 쓰입니다.", 9))

    pixel_signal = _pixel_evidence_signal(pixel_analysis)
    if pixel_signal:
        signals.append(pixel_signal)
    model_signal = _model_evidence_signal(model_analysis)
    if model_signal:
        signals.append(model_signal)
    if ocr_text_analysis and ocr_text_analysis.score >= 35:
        signals.append(EvidenceSignal("이미지 OCR 텍스트 AI 문체", f"이미지 OCR sidecar 텍스트 score={ocr_text_analysis.score}.", min(30, max(12, ocr_text_analysis.score // 2))))
    provenance_signal = _content_provenance_signal(content_provenance)
    if provenance_signal:
        signals.append(provenance_signal)
    for title, detail, weight in forensic_signal_weights(timeline_consistency, software_traces):
        signals.append(EvidenceSignal(title, detail, weight))

    limitations = ["기본 분석은 메타데이터와 파일 헤더 중심의 빠른 선별 도구입니다."]
    if not metadata:
        limitations.append("메타데이터가 없거나 읽지 못했습니다. 이는 사람이 만든 파일이라는 뜻이 아닙니다.")
    if not dimensions:
        limitations.append("이미지 크기를 파일 헤더에서 확인하지 못했습니다.")
    if pixel_analysis:
        limitations.extend(pixel_analysis.limitations)
    if model_analysis:
        limitations.extend(model_analysis.limitations)
    if ocr_text_analysis:
        limitations.append("이미지 OCR 텍스트 분석은 .ocr.txt sidecar가 있을 때만 적용됩니다.")
    if content_provenance:
        limitations.extend(string_list(content_provenance.get("limitations")))

    return _build_result(
        signals,
        subject="사진",
        source_guess=source_guess,
        limitations=limitations,
        force_unknown=not metadata and not dimensions and not (pixel_analysis and pixel_analysis.available),
        pixel_analysis=pixel_analysis,
        model_analysis=model_analysis,
        content_provenance=content_provenance or {},
        file_integrity=file_integrity or {},
        timeline_consistency=timeline_consistency or {},
        software_traces=software_traces or {},
    )


def analyze_video_forensics(
    metadata: dict[str, str],
    *,
    video_metadata: dict[str, object],
    content_provenance: dict[str, object] | None = None,
    file_integrity: dict[str, object] | None = None,
    timeline_consistency: dict[str, object] | None = None,
    software_traces: dict[str, object] | None = None,
) -> ClassificationResult:
    signals: list[EvidenceSignal] = []
    source_metadata = {key: value for key, value in metadata.items() if not key.lower().startswith("file.")}
    source_guess = _direct_tool_guess(source_metadata, media="video") or SourceGuess.unknown("영상 출처를 판단할 명시적 도구 단서가 없습니다.")
    if source_guess.confidence in {SourceConfidence.MEDIUM, SourceConfidence.HIGH}:
        signals.append(EvidenceSignal("영상 생성/편집 도구 메타데이터", source_guess.reasons[0] if source_guess.reasons else "영상 도구 단서가 발견되었습니다.", 34 if source_guess.confidence == SourceConfidence.HIGH else 22))
    provenance_signal = _content_provenance_signal(content_provenance)
    if provenance_signal:
        signals.append(provenance_signal)
    for title, detail, weight in forensic_signal_weights(timeline_consistency, software_traces):
        signals.append(EvidenceSignal(title, detail, weight))
    if video_metadata.get("available"):
        fmt = object_value(video_metadata.get("format"))
        detail = str(fmt.get("format_name", "container metadata available"))
        signals.append(EvidenceSignal("영상 컨테이너 메타데이터 확보", f"ffprobe로 {detail} 컨테이너 정보를 확보했습니다.", 0))
    limitations = [
        "영상 파일 본문 분석은 메타데이터/컨테이너/프로비넌스 중심입니다.",
        "프레임 단위 조작 판별은 video 명령으로 프레임을 추출한 뒤 scan/eval/video-report를 함께 봐야 합니다.",
    ]
    if video_metadata and not video_metadata.get("available"):
        limitations.append(str(video_metadata.get("error", "ffprobe metadata unavailable")))
    if content_provenance:
        limitations.extend(string_list(content_provenance.get("limitations")))
    return _build_result(
        signals,
        subject="영상",
        source_guess=source_guess,
        limitations=limitations,
        force_unknown=not signals and not video_metadata.get("available"),
        content_provenance=content_provenance or {},
        file_integrity=file_integrity or {},
        timeline_consistency=timeline_consistency or {},
        software_traces=software_traces or {},
        video_metadata=video_metadata or {},
    )


def analyze_audio_forensics(
    audio_analysis: dict[str, object],
    *,
    metadata: dict[str, str],
    file_integrity: dict[str, object] | None = None,
    timeline_consistency: dict[str, object] | None = None,
    software_traces: dict[str, object] | None = None,
) -> ClassificationResult:
    signals: list[EvidenceSignal] = []
    source_guess = _audio_source_guess(audio_analysis, metadata)
    if source_guess.confidence in {SourceConfidence.MEDIUM, SourceConfidence.HIGH}:
        signals.append(
            EvidenceSignal(
                "음성 생성 도구 메타데이터",
                source_guess.reasons[0] if source_guess.reasons else "음성 생성/합성 도구 단서가 발견되었습니다.",
                67 if source_guess.confidence == SourceConfidence.HIGH else 36,
            )
        )
    model_payload = object_value(audio_analysis.get("model"))
    model_score = int_value(model_payload.get("score"))
    if model_payload.get("available") and model_score >= 45:
        if model_score >= 82:
            weight, title = 67, "음성 모델 강한 의심"
        elif model_score >= 65:
            weight, title = 42, "음성 모델 의심"
        else:
            weight, title = 24, "음성 모델 약한 의심"
        signals.append(EvidenceSignal(title, f"{model_payload.get('model', 'audio-model')}: {model_payload.get('detail', '')}", weight))
    signal_payload = object_value(audio_analysis.get("signal"))
    signal_score = int_value(signal_payload.get("score"))
    if signal_score >= 25:
        signals.append(
            EvidenceSignal(
                "음성 파형/구간 이상 신호",
                (
                    f"signal_score={signal_score}, clipping={signal_payload.get('clipping_ratio', 0)}, "
                    f"silence={signal_payload.get('silence_ratio', 0)}, zcr={signal_payload.get('zero_crossing_rate', 0)}"
                ),
                min(30, max(12, signal_score)),
            )
        )
    for title, detail, weight in forensic_signal_weights(timeline_consistency, software_traces):
        signals.append(EvidenceSignal(title, detail, weight))
    limitations = [
        "음성 딥페이크 판별은 코덱, 마이크, 스피커, 방음, 언어, 재녹음 조건에 민감합니다.",
        "메타데이터 제거/재인코딩된 음성은 모델 및 세그먼트 분석 의존도가 높습니다.",
    ]
    for item in string_list(audio_analysis.get("limitations")):
        limitations.append(str(item))
    return _build_result(
        signals,
        subject="음성",
        source_guess=source_guess,
        limitations=limitations,
        force_unknown=not signals,
        file_integrity=file_integrity or {},
        timeline_consistency=timeline_consistency or {},
        software_traces=software_traces or {},
        audio_analysis=audio_analysis,
    )
