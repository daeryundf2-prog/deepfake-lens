from __future__ import annotations

from .core_models import SourceConfidence, SourceGuess
from .json_types import int_value, object_rows, object_value
from .source_registry import get_ai_source_profile, match_ai_source_profile


def guess_image_source(metadata: dict[str, str]) -> SourceGuess:
    blob = "\n".join(f"{key}: {value}" for key, value in metadata.items())
    normalized = blob.lower()
    if not normalized.strip():
        return SourceGuess.unknown()

    if _looks_like_comfyui(normalized):
        return _profile_source_guess("comfyui", SourceConfidence.HIGH, "ComfyUI workflow/prompt 구조가 발견되었습니다.")
    if _looks_like_a1111(normalized):
        return _profile_source_guess("stable-diffusion-a1111", SourceConfidence.HIGH, "프롬프트, steps, sampler, CFG, seed 같은 A1111 생성 파라미터가 발견되었습니다.")

    direct = _direct_tool_guess(metadata, media="image")
    if direct:
        return direct

    if _contains_generation_fields(normalized):
        return SourceGuess("AI 생성 메타데이터 추정", SourceConfidence.MEDIUM, ["prompt/model/seed/CFG 계열 필드가 발견되었습니다."])
    return SourceGuess.unknown()


def guess_text_source(normalized_text: str, ai_identity_hits: int) -> SourceGuess:
    direct = _direct_tool_guess({"text.body": normalized_text}, media="text")
    if direct:
        return direct
    if "bard" in normalized_text:
        return _profile_source_guess("google-imagen-gemini-veo", SourceConfidence.MEDIUM, "원문에 Gemini 또는 Bard가 직접 언급되었습니다.")
    if ai_identity_hits:
        return SourceGuess("AI 어시스턴트 문체 추정", SourceConfidence.MEDIUM, ["AI 또는 언어 모델임을 직접 암시하는 문구가 있습니다."])
    return SourceGuess.unknown()


def _audio_source_guess(audio_analysis: dict[str, object], metadata: dict[str, str]) -> SourceGuess:
    direct = _direct_tool_guess(metadata, media="audio")
    if direct:
        return direct
    metadata_rows = [row for row in object_rows(audio_analysis.get("evidence")) if row.get("type") == "metadata"]
    if metadata_rows:
        score = max(int_value(row.get("score")) for row in metadata_rows)
        detail = str(metadata_rows[0].get("detail", "음성 생성 도구 메타데이터 단서가 발견되었습니다."))
        confidence = SourceConfidence.HIGH if score >= 67 else SourceConfidence.MEDIUM
        return SourceGuess("음성 생성/복제 도구 추정", confidence, [detail])
    model_payload = object_value(audio_analysis.get("model"))
    if model_payload.get("available") and int_value(model_payload.get("score")) >= 65:
        return SourceGuess("음성 딥페이크 모델 추정", SourceConfidence.MEDIUM, [str(model_payload.get("detail", "audio model score exceeded threshold"))])
    return SourceGuess.unknown("음성 출처를 판단할 메타데이터나 모델 단서가 부족합니다.")


def _direct_tool_guess(evidence: dict[str, str], *, media: str) -> SourceGuess | None:
    match = match_ai_source_profile(evidence, media=media)
    if not match:
        return None
    reasons_value = match.get("reasons")
    response_value = match.get("response_guidance")
    confidence = SourceConfidence(str(match.get("confidence", SourceConfidence.UNKNOWN.value)))
    return SourceGuess(
        str(match.get("label", "출처 단서 없음")),
        confidence,
        [str(item) for item in reasons_value] if isinstance(reasons_value, list) else [],
        key=str(match.get("key", "")),
        family=str(match.get("family", "")),
        response=[str(item) for item in response_value] if isinstance(response_value, list) else [],
    )


def _profile_source_guess(key: str, confidence: SourceConfidence, reason: str) -> SourceGuess:
    profile = get_ai_source_profile(key)
    if profile is None:
        return SourceGuess(key, confidence, [reason])
    return SourceGuess(
        profile.label,
        confidence,
        [reason],
        key=profile.key,
        family=profile.family,
        response=list(profile.response_guidance),
    )


def _looks_like_a1111(normalized: str) -> bool:
    has_prompt_block = "negative prompt" in normalized or "png.parameters" in normalized
    hits = sum(1 for marker in ["steps:", "sampler:", "cfg scale", "seed:", "model hash", "model:"] if marker in normalized)
    return has_prompt_block and hits >= 2


def _looks_like_comfyui(normalized: str) -> bool:
    has_workflow = "png.workflow" in normalized or "png.prompt" in normalized or '"workflow"' in normalized or "comfyui" in normalized
    hits = sum(1 for marker in ["ksampler", "checkpointloadersimple", "loraloader", '"class_type"', '"inputs"', '"widgets_values"'] if marker in normalized)
    return has_workflow and hits >= 1


def _contains_generation_fields(normalized: str) -> bool:
    fields = ["prompt", "negative prompt", "seed", "cfg", "sampler", "model hash", "model_name", "lora", "checkpoint"]
    return sum(1 for field in fields if field in normalized) >= 2
