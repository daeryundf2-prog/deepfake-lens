from __future__ import annotations

import json
from pathlib import Path
from typing import Final

from deepfake_lens.claim_policy.status_contract import (
    has_forbidden_public_claim,
)

REQUIRED_FLOW_KEYS: Final = (
    "evidenceSource",
    "mediaVideoCandidates",
    "candidateSuspicion",
    "analysis",
    "verification",
    "export",
    "report",
)
NOT_COURT_READY: Final = "not court" "-ready"
REPORT_REVIEW_WORDING: Final = "report not court" "-ready until reviewed"


def classify_console(raw: str) -> dict[str, object]:
    errors: list[dict[str, object]] = []
    warnings: list[str] = []
    info: list[str] = []
    for line in (row.strip() for row in raw.splitlines()):
        if not line or line == "(no console output captured)":
            continue
        lowered = line.lower()
        if "[error]" in lowered or "uncaught" in lowered or "failed to load resource" in lowered:
            errors.append(
                {
                    "message": line,
                    "classified": False,
                    "classification": "unclassified",
                }
            )
        elif "[warning]" in lowered or "[warn]" in lowered:
            warnings.append(line)
        else:
            info.append(line)
    return {
        "errors": errors,
        "warnings": warnings,
        "info": info,
        "unclassifiedErrors": errors,
        "counts": {
            "errors": len(errors),
            "warnings": len(warnings),
            "info": len(info),
        },
        "passed": not errors,
    }


def validate_claim_evidence(evidence: dict[str, object]) -> dict[str, bool]:
    body_text = _text(evidence, "bodyText")
    analysis_text = " ".join(
        (_text(evidence, "analysisText"), _text(evidence, "analysisToken"))
    )
    report_text = " ".join(
        (_text(evidence, "reportText"), _text(evidence, "reportToken"))
    )
    forbidden = has_forbidden_public_claim(body_text)
    analysis_wording = any(
        phrase in analysis_text
        for phrase in (
            "candidate signal",
            "analysis output",
            "detector output requires review",
            "detector output requires expert review",
            "탐지기 출력 전문가 검토 필요",
        )
    )
    review_required = any(
        phrase in analysis_text
        for phrase in ("requires review", "requires expert review", "전문가 검토 필요")
    )
    report_wording = (
        REPORT_REVIEW_WORDING in report_text
        or (
            "report" in report_text
            and NOT_COURT_READY in report_text
            and ("review" in report_text or "expert" in report_text)
        )
        or "전문가 검토 전 보고서는 법정 제출 준비 상태가 아닙니다" in report_text
    )
    return {
        "candidateSignalExpertReview": analysis_wording and review_required and not forbidden,
        "reportNotCourtReadyExpertReview": report_wording and not forbidden,
        "forbiddenConfirmation": forbidden,
    }


def layout_failures(layout: dict[str, object]) -> tuple[str, ...]:
    failures: list[str] = []
    if layout.get("horizontalOverflow") is not False:
        failures.append("horizontal-overflow")
    primary = _mapping(layout.get("primaryCta"))
    if primary.get("visible") is not True:
        failures.append("primary-cta-hidden")
    if primary.get("inViewport") is not True:
        failures.append("primary-cta-out-of-viewport")
    viewport = _mapping(layout.get("viewport"))
    rect = _mapping(primary.get("rect"))
    if rect and viewport.get("width") == 375 and (
        _number(rect.get("height")) < 44 or _number(rect.get("width")) < 44
    ):
        failures.append("primary-cta-unusable-at-375")
    flow = _mapping(layout.get("requiredFlow"))
    for key in REQUIRED_FLOW_KEYS:
        stage = _mapping(flow.get(key))
        if stage.get("visible") is not True:
            failures.append(f"required-flow-{_kebab(key)}-hidden")
        if stage.get("inViewport") is not True:
            failures.append(f"required-flow-{_kebab(key)}-out-of-viewport")
    if layout.get("requiredFlowVisible") is not True:
        failures.append("required-flow-not-visible")
    if layout.get("requiredFlowInViewport") is not True:
        failures.append("required-flow-not-in-viewport")
    glance = _mapping(layout.get("workbenchAtAGlance"))
    for key in ("decisionPanel", "candidatePanel"):
        panel = _mapping(glance.get(key))
        if panel.get("visible") is not True:
            failures.append(f"{_kebab(key)}-hidden")
        if panel.get("inViewport") is not True:
            failures.append(f"{_kebab(key)}-out-of-first-viewport")
    if layout.get("candidateAnalysisVerificationDistinct") is not True:
        failures.append("candidate-analysis-verification-not-distinct")
    claims = _mapping(layout.get("claims"))
    for key in (
        "candidateSignalExpertReview",
        "candidateUnvalidatedOrVerificationRequired",
        "exportDraft",
        "reportNotCourtReadyExpertReview",
    ):
        if claims.get(key) is not True:
            failures.append(f"claim-{_kebab(key)}-missing")
    if claims.get("forbiddenConfirmation") is True:
        failures.append("forbidden-fake-or-authentic-confirmation")
    checks = _mapping(layout.get("overlapClippingChecks"))
    if _list(checks.get("overlaps")):
        failures.append("overlapping-controls")
    if _list(checks.get("clipped")):
        failures.append("clipped-content")
    if _list(checks.get("pushedOffControls")):
        failures.append("pushed-off-controls")
    if _list(checks.get("cjkClipping")):
        failures.append("cjk-clipping")
    return tuple(failures)


def validate_language_state(
    evidence: dict[str, object], language: str
) -> tuple[str, ...]:
    failures: list[str] = []
    expected_en = "true" if language == "en" else "false"
    expected_ko = "true" if language == "ko" else "false"
    if evidence.get("lang") != language or evidence.get("activeLanguage") != language:
        failures.append(f"{language}-language-state-mismatch")
    if evidence.get("enPressed") != expected_en:
        failures.append(f"{language}-en-aria-state-mismatch")
    if evidence.get("koPressed") != expected_ko:
        failures.append(f"{language}-ko-aria-state-mismatch")
    rows = _list(evidence.get("resultRows"))
    if not rows:
        failures.append(f"{language}-result-rows-missing")
    for index, raw_row in enumerate(rows, start=1):
        row = _mapping(raw_row)
        risk = str(row.get("riskCell", "")).strip().lower()
        source = str(row.get("sourceCell", "")).strip().lower()
        if language == "en":
            if risk in {"높음", "중간", "낮음"}:
                failures.append(f"en-row-{index}-korean-risk-residue")
            if "출처" in source:
                failures.append(f"en-row-{index}-korean-source-residue")
            if risk not in {"high", "medium", "low"}:
                failures.append(f"en-row-{index}-risk-label-unstable")
        elif risk not in {"높음", "중간", "낮음"}:
            failures.append(f"ko-row-{index}-risk-label-unstable")
        if language == "ko" and "출처" not in source:
            failures.append(f"ko-row-{index}-source-label-unstable")
    return tuple(failures)


def write_json(path: Path, payload: dict[str, object]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _kebab(value: str) -> str:
    chars: list[str] = []
    for char in value:
        if char.isupper():
            chars.extend(("-", char.lower()))
        else:
            chars.append(char)
    return "".join(chars)


def _text(evidence: dict[str, object], key: str) -> str:
    return str(evidence.get(key, "")).strip().lower()


def _number(value: object) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return 0.0
