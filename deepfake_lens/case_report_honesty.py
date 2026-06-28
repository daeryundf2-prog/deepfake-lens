from __future__ import annotations

from html import escape


def build_claim_honesty(payload: dict[str, object]) -> dict[str, object]:
    file_rows = _rows(payload.get("file_evidence"))
    claim_policy = _mapping(payload.get("claim_policy"))
    claim_strength = _mapping(payload.get("claim_strength"))
    verdict = _mapping(payload.get("verdict"))
    lanes = _detector_lanes(file_rows)
    return {
        "version": "deepfake-lens-claim-honesty-v1",
        "detector_lanes": lanes,
        "unsupported_lanes": [str(row["lane"]) for row in lanes if row.get("status") == "unsupported"],
        "threshold_source": _threshold_sources(file_rows),
        "confidence_claim_level": {
            "claim_level": str(payload.get("claim_level", verdict.get("claim_level", "L0"))),
            "claim_strength": str(claim_strength.get("level", "L0")),
            "confidence": str(verdict.get("confidence", "unknown")),
        },
        "why_not_stronger": _why_not_stronger(claim_strength, verdict),
        "wording_blocks": _wording_blocks(payload, claim_policy, claim_strength),
        "false_positive_note": "False positive note: metadata, transcoding, compression, or detector bias can make authentic media look suspicious.",
        "false_negative_note": "False negative note: metadata-stripped or novel generated media can pass local detectors, especially without held-out calibration.",
        "manual_review_language": "Manual review is required when evidence lanes conflict, are unsupported, or are below calibrated claim gates.",
        "top_evidence_signals": _top_evidence_signals(payload),
    }


def claim_honesty_markdown_lines(payload: dict[str, object]) -> list[str]:
    honesty = _honesty(payload)
    wording = _mapping(honesty.get("wording_blocks"))
    lines = [
        "",
        "## Claim Honesty",
        "",
        f"- Detector lanes: {_lane_text(_rows(honesty.get('detector_lanes')))}",
        f"- Unsupported lanes: {', '.join(_strings(honesty.get('unsupported_lanes'))) or 'none'}",
        f"- Why not stronger: {'; '.join(_strings(honesty.get('why_not_stronger')))}",
        f"- {honesty.get('false_positive_note', '')}",
        f"- {honesty.get('false_negative_note', '')}",
        f"- Manual review: {honesty.get('manual_review_language', '')}",
        "",
        "### Allowed Wording",
        "",
    ]
    lines.extend(f"- {item}" for item in _strings(wording.get("allowed")))
    lines.extend(["", "### Forbidden Wording", ""])
    lines.extend(f"- {item}" for item in _forbidden_human_summary(_strings(wording.get("forbidden"))))
    return lines


def claim_honesty_html(payload: dict[str, object]) -> str:
    honesty = _honesty(payload)
    wording = _mapping(honesty.get("wording_blocks"))
    lanes = escape(_lane_text(_rows(honesty.get("detector_lanes"))))
    unsupported = escape(", ".join(_strings(honesty.get("unsupported_lanes"))) or "none")
    why = escape("; ".join(_strings(honesty.get("why_not_stronger"))))
    allowed = "".join(f"<li>{escape(item)}</li>" for item in _strings(wording.get("allowed")))
    forbidden = "".join(f"<li>{escape(item)}</li>" for item in _forbidden_human_summary(_strings(wording.get("forbidden"))))
    return (
        "<section class=\"claim-honesty\">"
        "<h2>Claim Honesty</h2>"
        f"<p><strong>Detector lanes:</strong> {lanes}</p>"
        f"<p><strong>Unsupported lanes:</strong> {unsupported}</p>"
        f"<p><strong>Why not stronger:</strong> {why}</p>"
        f"<p>{escape(str(honesty.get('false_positive_note', '')))}</p>"
        f"<p>{escape(str(honesty.get('false_negative_note', '')))}</p>"
        f"<p><strong>Manual review:</strong> {escape(str(honesty.get('manual_review_language', '')))}</p>"
        f"<h3>Allowed wording</h3><ul>{allowed}</ul>"
        f"<h3>Forbidden wording</h3><ul>{forbidden}</ul>"
        "</section>"
    )


def _detector_lanes(file_rows: list[dict[str, object]]) -> list[dict[str, object]]:
    media_kinds = {str(row.get("media_kind", "")) for row in file_rows}
    classes = {item for row in file_rows for item in _strings(row.get("evidence_classes"))}
    return [
        _lane("metadata", "available" if "metadata_anomaly" in classes else "not_observed", "metadata is a hint, not proof"),
        _lane("pixel_model", "available" if "image" in media_kinds else "unsupported", "image pixel/model detector lane"),
        _lane("video", "available" if "video" in media_kinds else "unsupported", "video/frame detector lane"),
        _lane("audio", "available" if "audio" in media_kinds else "unsupported", "audio spoof detector lane"),
        _lane("source_attribution", "available" if "source_attribution" in classes else "unsupported", "closed-set source attribution only"),
        _lane("provenance", "available" if "verified_watermark_or_provenance" in classes else "unsupported", "official verifier evidence only"),
        _lane("fusion", "available" if len(classes.intersection({"ai_generated", "manipulated", "metadata_anomaly"})) > 1 else "unsupported", "multi-lane fusion"),
    ]


def _lane(lane: str, status: str, claim_role: str) -> dict[str, object]:
    return {"lane": lane, "status": status, "claim_role": claim_role}


def _threshold_sources(file_rows: list[dict[str, object]]) -> list[str]:
    values = []
    for row in file_rows:
        source = str(_mapping(row.get("threshold_basis")).get("source", "")).strip()
        if source and source not in values:
            values.append(source)
    return values


def _why_not_stronger(claim_strength: dict[str, object], verdict: dict[str, object]) -> list[str]:
    reasons = _strings(claim_strength.get("blockers")) or _strings(verdict.get("why_not_stronger"))
    return reasons or ["held-out metric and independent evidence gates are not satisfied"]


def _wording_blocks(payload: dict[str, object], claim_policy: dict[str, object], claim_strength: dict[str, object]) -> dict[str, object]:
    allowed = _strings(payload.get("recommended_wording")) or _strings(claim_policy.get("allowed_wording")) or _strings(claim_strength.get("allowed_phrases"))
    forbidden = _strings(claim_policy.get("forbidden_wording")) or _strings(claim_strength.get("forbidden_phrases"))
    return {
        "allowed": allowed or ["Use local triage wording and keep the result below certainty claims."],
        "forbidden": forbidden or ["Do not state legal proof, exact generator certainty, or guaranteed authenticity."],
    }


def _forbidden_human_summary(forbidden: list[str]) -> list[str]:
    if not forbidden:
        return ["Do not use certainty, legal, exact-generator, or authenticity-guarantee wording."]
    return [f"{len(forbidden)} blocked wording pattern(s) are suppressed from human reports; inspect machine JSON policy fields for audit."]


def _top_evidence_signals(payload: dict[str, object]) -> list[str]:
    values = []
    for card in _rows(payload.get("evidence_cards")):
        title = str(card.get("title", "")).strip()
        strength = str(card.get("strength", "")).strip()
        if title:
            values.append(f"{title}:{strength}" if strength else title)
    return values[:8]


def _honesty(payload: dict[str, object]) -> dict[str, object]:
    honesty = _mapping(payload.get("claim_honesty"))
    return honesty if honesty else build_claim_honesty(payload)


def _lane_text(lanes: list[dict[str, object]]) -> str:
    return ", ".join(f"{row.get('lane', '')}={row.get('status', '')}" for row in lanes)


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [_mapping(item) for item in value]


def _strings(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]
