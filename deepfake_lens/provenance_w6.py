from __future__ import annotations

from typing import Final

from .json_types import JsonObject, object_list, object_value


W6_STATE_VOCABULARY_VERSION: Final = "w6-provenance-state-v1"
W6_STATE_VOCABULARY: Final = (
    "verified_positive",
    "present_unverified",
    "tampered",
    "not_present",
    "tool_unavailable",
    "parse_error",
)


def build_w6_contract(
    *,
    status: str,
    canonical_status: str,
    report_state: str,
    c2pa_verification: JsonObject,
    watermark_verification: JsonObject,
) -> JsonObject:
    w6_state = _w6_state(
        status=status,
        canonical_status=canonical_status,
        report_state=report_state,
        c2pa_verification=c2pa_verification,
        watermark_verification=watermark_verification,
    )
    conflict_policy = _conflict_policy(status=status, canonical_status=canonical_status, w6_state=w6_state)
    return {
        "w6_state": w6_state,
        "w6_state_vocabulary_version": W6_STATE_VOCABULARY_VERSION,
        "w6_state_vocabulary": list(W6_STATE_VOCABULARY),
        "w6_claim_level": _w6_claim_level(w6_state=w6_state, conflict_policy=conflict_policy),
        "positive_signal_allowed": w6_state == "verified_positive" and conflict_policy == "no_conflict",
        "absence_interpretation": "inconclusive" if w6_state in {"not_present", "tool_unavailable", "parse_error"} else "not_absent",
        "conflict_policy": conflict_policy,
        "review_status": "review_needed" if conflict_policy == "review_needed" else "not_required",
        "human_authentic_inference_allowed": False,
        "w6_state_counts": {w6_state: 1},
    }


def build_w6_conflict_rows(items: list[JsonObject]) -> list[JsonObject]:
    rows: list[JsonObject] = []
    for item in items:
        if item.get("conflict_policy") != "review_needed":
            continue
        rows.append(
            {
                "path": str(item.get("path", "")),
                "status": str(item.get("status", "")),
                "canonical_status": str(item.get("canonical_status", "")),
                "w6_state": str(item.get("w6_state", "")),
                "review_status": "review_needed",
                "c2pa_status": str(object_value(item.get("c2pa_verification")).get("status", "")),
                "c2pa_source_type": str(object_value(item.get("c2pa_verification")).get("digital_source_type", "")),
                "watermark_status": str(object_value(item.get("watermark_verification")).get("status", "")),
                "watermark_provider_scope": str(object_value(item.get("watermark_verification")).get("provider_scope", "")),
            }
        )
    return rows


def render_w6_conflicts_markdown(payload: JsonObject) -> str:
    rows = [object_value(item) for item in object_list(payload.get("w6_conflicts", [])) if object_value(item)]
    lines = [
        "# W6 Provenance Conflicts",
        "",
        f"Report: {payload.get('version', '')}",
        f"Root: {payload.get('root', '')}",
        "",
    ]
    if not rows:
        lines.append("No W6 provenance conflicts were found.")
        return "\n".join(lines) + "\n"
    lines.extend(["| path | c2pa | watermark | w6_state | review |", "| --- | --- | --- | --- | --- |"])
    for row in rows:
        c2pa = f"{row.get('c2pa_status', '')} {row.get('c2pa_source_type', '')}".strip()
        watermark = f"{row.get('watermark_status', '')} {row.get('watermark_provider_scope', '')}".strip()
        lines.append(
            "| "
            + " | ".join(
                [
                    _md_cell(str(row.get("path", ""))),
                    _md_cell(c2pa),
                    _md_cell(watermark),
                    _md_cell(str(row.get("w6_state", ""))),
                    _md_cell(str(row.get("review_status", ""))),
                ]
            )
            + " |"
        )
    return "\n".join(lines) + "\n"


def _w6_state(
    *,
    status: str,
    canonical_status: str,
    report_state: str,
    c2pa_verification: JsonObject,
    watermark_verification: JsonObject,
) -> str:
    verifier_states = {_verifier_state(c2pa_verification), _verifier_state(watermark_verification)}
    if "parse_error" in verifier_states:
        return "parse_error"
    if "tampered" in verifier_states or status in {"tampered", "stripped"}:
        return "tampered"
    if canonical_status in {"verified_synthetic", "verified_camera_or_edit_history", "conflict"}:
        return "verified_positive"
    if report_state == "provenance_verifier_unavailable" or "tool_unavailable" in verifier_states:
        return "tool_unavailable"
    if status == "present_unverified":
        return "present_unverified"
    return "not_present"


def _verifier_state(result: JsonObject) -> str:
    status = str(result.get("status", ""))
    detail = str(result.get("verifier_status_detail", ""))
    limitation = str(result.get("limitation_code", ""))
    availability = str(result.get("availability_status", ""))
    if status == "parse_error" or limitation == "verifier_parse_error":
        return "parse_error"
    if status in {"tampered", "stripped"} or detail in {"tampered", "stripped"}:
        return "tampered"
    if status == "unsupported" and limitation == "verifier_missing":
        return "tool_unavailable"
    if availability in {"not_available", "template_invalid"}:
        return "tool_unavailable"
    return "not_present"


def _conflict_policy(*, status: str, canonical_status: str, w6_state: str) -> str:
    if canonical_status == "conflict" or status in {"tampered", "stripped"} or w6_state in {"tampered", "parse_error"}:
        return "review_needed"
    return "no_conflict"


def _w6_claim_level(*, w6_state: str, conflict_policy: str) -> str:
    if conflict_policy == "review_needed":
        return "review_required"
    if w6_state == "verified_positive":
        return "L5"
    if w6_state == "present_unverified":
        return "source_hint"
    return "none"


def _md_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")[:240]
