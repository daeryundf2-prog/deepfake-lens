from __future__ import annotations

import re

from .core_models import ClassificationResult, EvidenceSignal, RISK_LABELS, RiskBand, SourceConfidence, SourceGuess
from .core_result import _build_result
from .core_sources import guess_text_source

AI_IDENTITY_PHRASES = [
    "as an ai",
    "language model",
    "i cannot browse",
    "ai assistant",
    "인공지능으로서",
    "언어 모델",
    "제가 직접 경험할 수는",
    "실시간으로 확인할 수는",
]

SYNTHETIC_WRITING_PHRASES = [
    "결론적으로",
    "요약하자면",
    "다음과 같습니다",
    "중요한 것은",
    "다양한 관점",
    "균형 잡힌",
    "전반적으로",
    "필수적입니다",
    "도움이 됩니다",
    "it is important to note",
    "in conclusion",
    "overall",
    "from multiple perspectives",
    "balanced approach",
]

PERSONAL_ANCHORS = [
    "나",
    "저",
    "우리",
    "오늘",
    "어제",
    "내일",
    "엄마",
    "아빠",
    "친구",
    "학교",
    "회사",
    "집",
    "i",
    "me",
    "my",
    "we",
    "today",
    "yesterday",
    "tomorrow",
]


def analyze_text(text: str) -> ClassificationResult:
    trimmed = text.strip()
    if not trimmed:
        return ClassificationResult(
            score=0,
            band=RiskBand.UNKNOWN,
            band_label=RISK_LABELS[RiskBand.UNKNOWN],
            verdict="글에서 판단할 단서가 부족합니다.",
            signals=[],
            limitations=["분석할 원문이 비어 있습니다."],
            source_guess=SourceGuess.unknown(),
            next_checks=["분석할 원문을 더 길게 확보하세요."],
        )

    normalized = re.sub(r"\s+", " ", trimmed.lower())
    lines = [line.strip() for line in trimmed.splitlines() if line.strip()]
    sentences = [part.strip() for part in re.split(r"[.!?。！？\n]+", trimmed) if len(part.strip()) >= 8]
    words = re.findall(r"[\w']+", normalized, flags=re.UNICODE)
    signals: list[EvidenceSignal] = []

    identity_hits = sum(1 for phrase in AI_IDENTITY_PHRASES if phrase in normalized)
    if identity_hits:
        signals.append(EvidenceSignal("AI 자기표현 문구", f"AI 또는 언어 모델임을 암시하는 표현이 {identity_hits}개 발견되었습니다.", 35))

    phrase_hits = sum(1 for phrase in SYNTHETIC_WRITING_PHRASES if phrase in normalized)
    if phrase_hits >= 4:
        signals.append(EvidenceSignal("템플릿형 문장 전개", "요약/균형/결론형 연결 문구가 반복됩니다.", 22))
    elif phrase_hits >= 2:
        signals.append(EvidenceSignal("정형화된 연결 문구", f"자동 생성 글에서 자주 보이는 연결 표현이 {phrase_hits}개 보입니다.", 12))

    list_markers = sum(1 for line in lines if re.match(r"^(\d+[\).]|[-*•])\s+.+", line))
    if list_markers >= 6:
        signals.append(EvidenceSignal("과도하게 균일한 목록 구조", f"목록 항목이 {list_markers}개 이어집니다.", 18))
    elif list_markers >= 3:
        signals.append(EvidenceSignal("목록 중심 구성", "번호/불릿 구조가 두드러집니다.", 10))

    sentence_signal = _sentence_uniformity_signal(sentences)
    if sentence_signal:
        signals.append(sentence_signal)
    repeat_signal = _repeated_shingle_signal(words)
    if repeat_signal:
        signals.append(repeat_signal)
    generic_signal = _generic_text_signal(normalized, words)
    if generic_signal:
        signals.append(generic_signal)

    source_guess = guess_text_source(normalized, identity_hits)
    limitations = ["휴리스틱 기반 선별 결과이며 진위 판단이 아니라 검토 우선순위입니다."]
    if len(trimmed) < 240:
        limitations.append("짧은 글은 문체 통계가 불안정합니다.")
    if len(sentences) < 4:
        limitations.append("문장 수가 적어 반복도와 문장 길이 신호가 제한적입니다.")

    return _build_result(
        signals,
        subject="글",
        source_guess=source_guess,
        limitations=limitations,
        force_unknown=len(trimmed) < 24 and not signals and source_guess.confidence == SourceConfidence.UNKNOWN,
    )


def _sentence_uniformity_signal(sentences: list[str]) -> EvidenceSignal | None:
    if len(sentences) < 5:
        return None
    lengths = [max(1, len(re.findall(r"[\w']+", sentence, flags=re.UNICODE))) for sentence in sentences]
    average = sum(lengths) / len(lengths)
    variance = sum((length - average) ** 2 for length in lengths) / len(lengths)
    coefficient = (variance**0.5) / max(1.0, average)
    if average >= 18.0 and coefficient < 0.28:
        return EvidenceSignal("문장 길이 균일성", "여러 문장이 비슷한 길이로 이어집니다.", 15)
    if average >= 14.0 and coefficient < 0.38:
        return EvidenceSignal("낮은 문장 변주", "문장 길이 변화가 작습니다.", 9)
    return None


def _repeated_shingle_signal(words: list[str]) -> EvidenceSignal | None:
    if len(words) < 80:
        return None
    shingles = [" ".join(words[index : index + 3]) for index in range(len(words) - 2)]
    repeated = len(shingles) - len(set(shingles))
    ratio = repeated / max(1, len(shingles))
    if ratio >= 0.1:
        return EvidenceSignal("반복 어구", f"3단어 구문 반복률이 {int(ratio * 100)}% 입니다.", 16)
    if ratio >= 0.055:
        return EvidenceSignal("약한 반복 패턴", "비슷한 구문이 여러 번 재사용됩니다.", 8)
    return None


def _generic_text_signal(normalized: str, words: list[str]) -> EvidenceSignal | None:
    if len(words) < 70:
        return None
    has_number_or_date = re.search(r"\d{1,4}([./:-]\d{1,2})?", normalized) is not None
    personal_anchor_count = sum(1 for anchor in PERSONAL_ANCHORS if re.search(rf"(^|\s){re.escape(anchor)}($|\s)", normalized))
    if not has_number_or_date and personal_anchor_count == 0:
        return EvidenceSignal("개인 맥락 부족", "긴 글인데 날짜, 수치, 구체적 경험 단서가 거의 없습니다.", 8)
    return None
