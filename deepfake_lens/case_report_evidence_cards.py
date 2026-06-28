from __future__ import annotations

from .case_report_core_values import _dict_value, _int_value, _list_value, _string_list

def _evidence_cards(scan_payload: dict[str, object], video_payload: dict[str, object], audio_payload: dict[str, object], *, threshold: int) -> list[dict[str, object]]:
    cards: list[dict[str, object]] = []
    for index, item_value in enumerate(_list_value(scan_payload.get("items"))):
        if not isinstance(item_value, dict):
            continue
        item = _dict_value(item_value)
        result = _dict_value(item.get("result"))
        for signal_index, signal_value in enumerate(_list_value(result.get("signals"))):
            if not isinstance(signal_value, dict):
                continue
            signal = _dict_value(signal_value)
            cards.append(
                _card(
                    title=str(signal.get("title", "분석 신호")),
                    category=_signal_category(str(signal.get("title", ""))),
                    strength=_strength_from_weight(signal.get("weight")),
                    supports="ai_generated" if _int_value(result.get("score")) >= threshold else "inconclusive",
                    detail=str(signal.get("detail", "")),
                    raw_reference=f"scan.items[{index}].result.signals[{signal_index}]",
                    limitations=["단일 신호만으로 조작 여부를 확정하지 않습니다."],
                )
            )
        provenance = _dict_value(result.get("content_provenance"))
        if provenance.get("available"):
            cards.append(
                _card(
                    title="콘텐츠 provenance 단서",
                    category="provenance",
                    strength="verified" if provenance.get("status") == "verified" else "moderate",
                    supports="source_hint",
                    detail=f"status={provenance.get('status')}, type={provenance.get('provenance_type')}",
                    raw_reference=f"scan.items[{index}].result.content_provenance",
                    limitations=["공식 verifier 산출물이 없으면 검증 완료로 보지 않습니다."],
                )
            )
    report = _dict_value(video_payload.get("report"))
    for index, video_value in enumerate(_list_value(report.get("videos"))):
        if not isinstance(video_value, dict):
            continue
        video = _dict_value(video_value)
        score = _int_value(video.get("score"))
        timeline = _dict_value(video.get("timeline"))
        temporal_motion = _dict_value(video.get("temporal_motion"))
        if score >= threshold or _int_value(timeline.get("suspicious_frame_count")) > 0:
            cards.append(
                _card(
                    title="영상 프레임 조작 의심 신호",
                    category="video",
                    strength="strong" if score >= threshold else "moderate",
                    supports="manipulated",
                    detail=(
                        f"video_score={score}, frame_score={video.get('frame_score', score)}, "
                        f"frame_pixel_score={video.get('frame_pixel_score', '')}, "
                        f"temporal_motion_score={temporal_motion.get('score', video.get('temporal_motion_score', 0))}, "
                        f"suspicious_frames={timeline.get('suspicious_frame_count', 0)}, "
                        f"first_timestamp={timeline.get('first_suspicious_timestamp_seconds')}"
                    ),
                    raw_reference=f"video.report.videos[{index}]",
                    limitations=["현재 영상 점수는 추출 프레임과 temporal residual 기반 baseline이며 raw pixel 점수는 단독 판정 근거가 아닌 진단 단서입니다."],
                )
            )
    for index, item_value in enumerate(_list_value(audio_payload.get("items"))):
        if not isinstance(item_value, dict):
            continue
        item = _dict_value(item_value)
        score = _int_value(item.get("score"))
        top_segments = _list_value(item.get("top_segments"))
        if score >= threshold or top_segments:
            cards.append(
                _card(
                    title="음성 딥페이크 의심 신호",
                    category="audio",
                    strength="strong" if score >= threshold else "moderate",
                    supports="synthetic_audio" if score >= threshold else "inconclusive",
                    detail=(
                        f"audio_score={score}, confidence={item.get('confidence', '')}, "
                        f"top_segments={len(top_segments)}"
                    ),
                    raw_reference=f"audio.items[{index}]",
                    limitations=["음성 점수는 코덱/통화/재녹음 조건에 민감하므로 held-out 데이터 보정이 필요합니다."],
                )
            )
    if not cards:
        cards.append(
            _card(
                title="확정 단서 부족",
                category="inconclusive",
                strength="not_evidence",
                supports="inconclusive",
                detail="분석 가능한 신호가 부족하거나 기준치를 넘는 신호가 없습니다.",
                raw_reference="case_report.evidence_cards",
                limitations=["단서 없음은 조작 아님을 뜻하지 않습니다."],
            )
        )
    return cards[:50]

def _case_verdict(evidence_cards: list[dict[str, object]], claim_policy: dict[str, object], *, threshold: int) -> dict[str, object]:
    levels = _dict_value(claim_policy.get("claim_levels"))
    claim_strength = _dict_value(claim_policy.get("claim_strength"))
    evidence_basis = _dict_value(claim_policy.get("evidence_basis"))
    limitations = _string_list(claim_policy.get("limitations"))
    recommended_wording = _string_list(claim_policy.get("recommended_wording"))
    max_score = max((_card_score(card) for card in evidence_cards), default=0)
    verified = any(card.get("strength") == "verified" for card in evidence_cards)
    strong = any(card.get("strength") == "strong" for card in evidence_cards)
    moderate = any(card.get("strength") == "moderate" for card in evidence_cards)
    strength_level = str(claim_strength.get("level", "L0"))
    if verified:
        label, confidence = "verified_provenance", "high"
    elif strong and max_score >= threshold and strength_level in {"L3", "L4"}:
        label, confidence = "likely_ai_or_manipulated", "moderate"
    elif strong or moderate:
        label, confidence = "suspicious", "low"
    else:
        label, confidence = "inconclusive", "unknown"
    return {
        "label": label,
        "confidence": confidence,
        "score": max_score,
        "threshold": threshold,
        "claim_level": str(claim_strength.get("level", claim_policy.get("max_allowed_level", "none"))),
        "evidence_basis": evidence_basis,
        "limitations": limitations,
        "recommended_wording": recommended_wording,
        "claim_strength_level": strength_level,
        "claim_strength_label": claim_strength.get("label_ko", ""),
        "why_not_stronger": claim_strength.get("blockers", []),
        "allowed_wording": claim_strength.get("allowed_phrases", []),
        "forbidden_wording": claim_strength.get("forbidden_phrases", []),
        "claim_policy_summary": {
            key: value.get("allowed") if isinstance(value, dict) else False for key, value in levels.items()
        },
    }

def _card(*, title: str, category: str, strength: str, supports: str, detail: str, raw_reference: str, limitations: list[str]) -> dict[str, object]:
    return {
        "title": title,
        "category": category,
        "strength": strength,
        "supports": supports,
        "detail": detail,
        "raw_reference": raw_reference,
        "limitations": limitations,
    }

def _signal_category(title: str) -> str:
    lowered = title.lower()
    if "메타데이터" in title or "metadata" in lowered:
        return "metadata"
    if "pixel" in lowered or "픽셀" in title or "노이즈" in title:
        return "pixel"
    if "model" in lowered or "모델" in title:
        return "model"
    if "provenance" in lowered or "c2pa" in lowered or "synthid" in lowered:
        return "provenance"
    return "heuristic"

def _strength_from_weight(value: object) -> str:
    weight = _int_value(value)
    if weight >= 60:
        return "strong"
    if weight >= 25:
        return "moderate"
    if weight > 0:
        return "weak"
    return "not_evidence"

def _card_score(card: dict[str, object]) -> int:
    strength = str(card.get("strength") or "")
    return {"verified": 101, "strong": 75, "moderate": 50, "weak": 25}.get(strength, 0)
