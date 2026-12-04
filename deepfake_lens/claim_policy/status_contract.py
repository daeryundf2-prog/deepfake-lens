from __future__ import annotations

import re
from typing import Final, TypeAlias

StatusLabelMap: TypeAlias = dict[str, dict[str, str]]

REQUIRED_STATUS_TOKENS: Final = (
    "candidate-unvalidated",
    "verification required",
    "analysis pending",
    "detector output requires review",
    "export draft",
    "report not court-ready until reviewed",
)

STATUS_TOKENS: Final = (
    "local-first",
    "verification required",
    "idle",
    "candidate-unvalidated",
    "authorization required",
    "analysis pending",
    "hash/check pending",
    "custody/audit notes pending",
    "detector output requires review",
    "claim boundary",
    "export draft",
    "export draft ready",
    "report not court-ready until reviewed",
)

STATUS_LABELS: Final[StatusLabelMap] = {
    "en": {token: token for token in STATUS_TOKENS},
    "ko": {
        "local-first": "로컬 우선",
        "verification required": "검증 필요",
        "idle": "대기",
        "candidate-unvalidated": "후보 미검증",
        "authorization required": "권한 확인 필요",
        "analysis pending": "분석 대기",
        "hash/check pending": "해시/확인 대기",
        "custody/audit notes pending": "보관·감사 메모 대기",
        "detector output requires review": "탐지기 출력 전문가 검토 필요",
        "claim boundary": "클레임 경계",
        "export draft": "내보내기 초안",
        "export draft ready": "내보내기 초안 준비",
        "report not court-ready until reviewed": "전문가 검토 전 보고서는 법정 제출 준비 상태가 아닙니다",
    },
}

FORBIDDEN_CLAIM_PHRASES: Final = (
    "production-ready",
    "court-ready",
    "court-certified",
    "forensically proven",
    "guaranteed integrity",
    "automated court-grade verification",
    "fully verified",
    "deepfake proven",
    "fake confirmed",
    "authentic confirmed",
    "legally admissible",
    "commercial-grade",
    "strong-local",
    "external-verification-supported",
    "L4.5",
    "L4",
    "법적 확정",
    "딥페이크 확정",
    "진위 확정",
)

FORBIDDEN_PUBLIC_SURFACE_CLAIM_PHRASES: Final = tuple(
    phrase
    for phrase in FORBIDDEN_CLAIM_PHRASES
    if not any(f"not {phrase.lower()}" in token for token in STATUS_TOKENS)
)

APPROVED_NEGATIVE_CLAIM_PHRASES: Final = (
    "report not court-ready until reviewed",
    "report is not court-ready pending expert review",
)

AFFIRMATIVE_FORBIDDEN_CLAIM_PATTERN: Final = re.compile(
    r"\b(?:is|are)\s+(?:court-ready|verified|fake|authentic|production-strength)\b",
    re.IGNORECASE,
)

FORBIDDEN_CLAIM_RG_PATTERN: Final = "|".join(
    re.escape(phrase) for phrase in FORBIDDEN_CLAIM_PHRASES
)

FORBIDDEN_CLAIM_PATTERN: Final = re.compile(FORBIDDEN_CLAIM_RG_PATTERN, re.IGNORECASE)


def has_forbidden_public_claim(text: str) -> bool:
    """Reject affirmative strength claims while allowing approved negative wording."""
    normalized = text.lower()
    for approved in APPROVED_NEGATIVE_CLAIM_PHRASES:
        normalized = normalized.replace(approved, " ")
    return bool(
        FORBIDDEN_CLAIM_PATTERN.search(normalized)
        or AFFIRMATIVE_FORBIDDEN_CLAIM_PATTERN.search(normalized)
    )
