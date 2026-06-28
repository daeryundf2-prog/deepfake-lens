from __future__ import annotations

from typing import Final

from .case_report_explanation_fields import REASON_CODE_TAXONOMY, enrich_file_evidence
from .claims import CLAIM_ALLOWED_PHRASES, CLAIM_STRENGTH_LABELS, CLAIM_STRENGTH_LEVELS, CLAIM_STRENGTH_RANK
from .json_types import JsonObject, object_rows, object_value, string_list

EXPLANATION_VERSION: Final = "deepfake-lens-case-explanation-v1"
BOUNDARY_VERSION: Final = "deepfake-lens-claim-boundary-v1"


def attach_case_explanation(payload: JsonObject) -> None:
    enrich_file_evidence(payload)
    explanation = build_case_explanation(payload)
    claim_boundary = object_value(explanation.get("claim_boundary"))
    payload["case_explanation"] = explanation
    payload["claim_boundary"] = claim_boundary
    honesty = object_value(payload.get("claim_honesty"))
    if honesty:
        honesty["claim_boundary"] = claim_boundary
        honesty["sample_only_lanes"] = string_list(claim_boundary.get("sample_only_lanes"))
        payload["claim_honesty"] = honesty


def build_case_explanation(payload: JsonObject) -> JsonObject:
    claim_boundary = _claim_boundary(payload)
    return {
        "version": EXPLANATION_VERSION,
        "why_suspicious": _why_suspicious(payload),
        "why_not_stronger": _why_not_stronger(payload),
        "reason_codes": _aggregate_reason_codes(payload),
        "reason_code_taxonomy": [dict(row) for row in REASON_CODE_TAXONOMY],
        "claim_strength_ladder": _claim_strength_ladder(),
        "lane_uncertainty": _lane_uncertainty(payload),
        "claim_boundary": claim_boundary,
    }


def _claim_boundary(payload: JsonObject) -> JsonObject:
    verdict = object_value(payload.get("verdict"))
    claim_strength = object_value(payload.get("claim_strength"))
    lane_uncertainty = _lane_uncertainty(payload)
    sample_only = [str(row.get("lane", "")) for row in lane_uncertainty if bool(row.get("sample_only"))]
    honesty = object_value(payload.get("claim_honesty"))
    w9_case_verdict = _w9_case_verdict(payload)
    claim_strength_level = _w9_capped_claim_strength_level(
        str(claim_strength.get("level", verdict.get("claim_strength_level", "L0"))),
        w9_case_verdict,
    )
    _, claim_strength_label = CLAIM_STRENGTH_LABELS.get(
        claim_strength_level,
        CLAIM_STRENGTH_LABELS["L0"],
    )
    return {
        "version": BOUNDARY_VERSION,
        "source": "case_explanation",
        "claim_strength_level": claim_strength_level,
        "claim_strength_label": claim_strength_label,
        "verdict_label": str(verdict.get("label", "inconclusive")),
        "confidence": str(verdict.get("confidence", "unknown")),
        "allowed_wording": _allowed_wording_for_level(claim_strength_level, claim_strength, verdict),
        "forbidden_wording_summary": "certainty, legal-proof, exact-generator, and authenticity-guarantee wording are blocked",
        "why_not_stronger": _why_not_stronger(payload),
        "reason_codes": _aggregate_reason_codes(payload),
        "lane_uncertainty": lane_uncertainty,
        "sample_only_lanes": sample_only,
        "unsupported_lanes": string_list(honesty.get("unsupported_lanes")),
        "limitations": string_list(payload.get("limitations"))[:8],
        "w9_case_verdict": w9_case_verdict,
    }


def _claim_strength_ladder() -> JsonObject:
    ladder: JsonObject = {}
    for level in CLAIM_STRENGTH_LEVELS:
        label, label_ko = CLAIM_STRENGTH_LABELS[level]
        ladder[level] = {
            "label": label,
            "label_ko": label_ko,
            "allowed_phrases": list(CLAIM_ALLOWED_PHRASES[level]),
            "boundary": _ladder_boundary(level),
        }
    return ladder


def _ladder_boundary(level: str) -> str:
    rank = CLAIM_STRENGTH_RANK.get(level, 0)
    if rank <= CLAIM_STRENGTH_RANK["L1"]:
        return "pipeline or weak-signal wording only"
    if rank <= CLAIM_STRENGTH_RANK["L3"]:
        return "calibrated local triage wording, not certainty"
    if rank == CLAIM_STRENGTH_RANK["L4"]:
        return "gate-backed lane triage only when all gates and independent lanes pass"
    return "external verifier or audit path only; no absolute certainty"


def _lane_uncertainty(payload: JsonObject) -> list[JsonObject]:
    honesty = object_value(payload.get("claim_honesty"))
    claim_strength = object_value(payload.get("claim_strength"))
    claim_level = str(claim_strength.get("level", "L0"))
    rank = CLAIM_STRENGTH_RANK.get(claim_level, 0)
    rows: list[JsonObject] = []
    for lane in object_rows(honesty.get("detector_lanes")):
        status = str(lane.get("status", "unsupported"))
        lane_name = str(lane.get("lane", ""))
        sample_only = status == "available" and rank < CLAIM_STRENGTH_RANK["L3"]
        rows.append(
            {
                "lane": lane_name,
                "status": status,
                "sample_only": sample_only,
                "claim_ceiling": claim_level if status == "available" else "L0",
                "uncertainty": _lane_uncertainty_text(lane_name, status, sample_only),
                "visible_in_cli_and_web": True,
            }
        )
    return rows


def _lane_uncertainty_text(lane: str, status: str, sample_only: bool) -> str:
    if sample_only:
        return "visible sample-only evidence; cannot raise claim strength without held-out calibration gates"
    if status != "available":
        return "lane is visible but unsupported or missing for this case"
    return f"{lane} lane contributes bounded evidence, not certainty"


def _w9_case_verdict(payload: JsonObject) -> JsonObject:
    contracts = _w9_contracts(payload)
    conflicts = _dedupe([conflict for contract in contracts for conflict in string_list(contract.get("conflicts"))])
    why_not = _dedupe([reason for contract in contracts for reason in string_list(contract.get("why_not_stronger"))])
    bands = [str(contract.get("case_verdict_band", "")) for contract in contracts if contract.get("case_verdict_band")]
    levels = [str(contract.get("capped_claim_level", "L0")) for contract in contracts]
    return {
        "version": "deepfake-lens-w9-case-verdict-v1",
        "case_verdict_band": _first_non_empty(bands, default="inconclusive"),
        "capped_claim_level": _weakest_level(levels),
        "weakest_required_modality_gate": _weakest_level([str(contract.get("weakest_required_modality_gate", "L0")) for contract in contracts]),
        "review_needed": bool(conflicts) or any(bool(contract.get("review_needed")) for contract in contracts),
        "conflicts": conflicts,
        "why_not_stronger": why_not or ["no W9 fusion contract was available for this case"],
        "lane_results": [row for contract in contracts for row in object_rows(contract.get("lane_results"))],
    }


def _w9_capped_claim_strength_level(raw_level: str, w9_case_verdict: JsonObject) -> str:
    lane_results = object_rows(w9_case_verdict.get("lane_results"))
    if not lane_results:
        return raw_level
    return _weakest_level([raw_level, str(w9_case_verdict.get("capped_claim_level", "L0"))])


def _allowed_wording_for_level(level: str, claim_strength: JsonObject, verdict: JsonObject) -> list[str]:
    if CLAIM_STRENGTH_RANK.get(level, 0) < CLAIM_STRENGTH_RANK.get(str(claim_strength.get("level", "L0")), 0):
        return list(CLAIM_ALLOWED_PHRASES.get(level, ()))
    return string_list(claim_strength.get("allowed_phrases")) or string_list(verdict.get("allowed_wording"))


def _w9_contracts(payload: JsonObject) -> list[JsonObject]:
    contracts: list[JsonObject] = []
    for item in object_rows(object_value(payload.get("scan")).get("top_items")):
        result = object_value(item.get("result"))
        explanation = object_value(result.get("explanation"))
        fusion_policy = object_value(explanation.get("fusion_policy"))
        contract = object_value(fusion_policy.get("w9_contract"))
        if contract:
            if not contract.get("conflicts"):
                contract["conflicts"] = string_list(fusion_policy.get("conflicts"))
            if not contract.get("review_needed"):
                contract["review_needed"] = bool(fusion_policy.get("review_needed"))
            contracts.append(contract)
    return contracts


def _weakest_level(levels: list[str]) -> str:
    rank = {"none": -1, "L0": 0, "L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}
    present = [level for level in levels if level]
    return min(present, key=lambda level: rank.get(level, 0), default="L0")


def _first_non_empty(values: list[str], *, default: str) -> str:
    for value in values:
        if value:
            return value
    return default


def _why_suspicious(payload: JsonObject) -> list[str]:
    reasons: list[str] = []
    for card in object_rows(payload.get("evidence_cards")):
        title = str(card.get("title", "")).strip()
        supports = str(card.get("supports", "")).strip()
        strength = str(card.get("strength", "")).strip()
        if title:
            reasons.append(f"{title} ({strength}, supports={supports})")
    return reasons or ["No threshold-crossing evidence was observed; absence of evidence is not proof of authenticity."]


def _why_not_stronger(payload: JsonObject) -> list[str]:
    claim_strength = object_value(payload.get("claim_strength"))
    verdict = object_value(payload.get("verdict"))
    honesty = object_value(payload.get("claim_honesty"))
    reasons = string_list(claim_strength.get("blockers")) + string_list(verdict.get("why_not_stronger")) + string_list(honesty.get("why_not_stronger"))
    return _dedupe(reasons) or ["held-out metric, provenance, or independent-lane gates are not satisfied"]


def _aggregate_reason_codes(payload: JsonObject) -> list[str]:
    codes: list[str] = []
    for row in object_rows(payload.get("file_evidence")):
        codes.extend(string_list(row.get("reason_codes")))
    return _dedupe(codes) or ["provenance_missing", "source_abstained"]


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result
