from __future__ import annotations

import hashlib
import json
from html import escape
from typing import Final

from .json_types import JsonObject, object_rows, object_value, string_list

CONSISTENCY_VERSION: Final = "deepfake-lens-claim-consistency-w10-v1"
STRONG_LEVELS: Final = {"L4", "L5"}
SUPPORT_ARTIFACTS: Final[tuple[tuple[str, str], ...]] = (
    ("scan", "support"),
    ("mixed", "support"),
    ("fusion_profile", "calibration"),
    ("threshold_profile", "calibration"),
)


def attach_claim_consistency(payload: JsonObject) -> None:
    existing = object_value(payload.get("claim_consistency"))
    if existing:
        return
    payload["claim_consistency"] = build_claim_consistency(payload)


def build_claim_consistency(payload: JsonObject) -> JsonObject:
    level = _claim_level(payload)
    rows = object_rows(payload.get("file_evidence"))
    why_not = _why_not_stronger(payload)
    missing = _missing_evidence(payload, rows, why_not)
    visible_why_not = _dedupe(why_not + missing)
    return {
        "version": CONSISTENCY_VERSION,
        "claim_level": level,
        "claim_label": _claim_label(payload),
        "verdict_label": str(object_value(payload.get("verdict")).get("label", "inconclusive")),
        "confidence": str(object_value(payload.get("verdict")).get("confidence", "unknown")),
        "claim_source": "claim_boundary",
        "why_not_stronger": visible_why_not,
        "missing_evidence": missing,
        "strong_claim_gates": _strong_claim_gates(payload, rows, level),
        "hashes": _hashes(payload, rows),
        "evidence": _evidence(payload, rows),
        "support_artifacts": _support_artifacts(),
    }


def build_support_claim_consistency(payload: JsonObject) -> JsonObject:
    scan_json = object_value(payload.get("scan_json"))
    limitations = [
        "Packaged scan, mixed, fusion-profile, and threshold-profile artifacts are support/calibration artifacts, not final verdicts.",
        "A separate claim policy or case report is required before stronger wording is used.",
    ]
    return {
        "version": CONSISTENCY_VERSION,
        "claim_level": "L1",
        "claim_label": "support artifact only",
        "verdict_label": "support_only",
        "confidence": "not_applicable",
        "claim_source": "scan_evidence_package",
        "why_not_stronger": limitations,
        "missing_evidence": ["case-level claim policy", "held-out benchmark gate", "verified provenance gate"],
        "strong_claim_gates": [],
        "hashes": {
            "file_sha256": str(scan_json.get("sha256", "")),
            "normalized_analysis_hash": _stable_hash({"scan_json": scan_json, "summary": payload.get("summary", {})}),
            "frame_extraction_hash": "",
            "audio_extraction_hash": "",
            "report_hash": _report_hash(payload),
            "output_fingerprints": object_value(payload.get("output_fingerprints")),
        },
        "evidence": {
            "metadata": {"source": "scan_json_package"},
            "timeline": {"status": "not_attached"},
            "model_outputs": {"status": "packaged_scan_rows"},
            "thresholds": {"threshold_source": "scan_json_package_only"},
            "confidence_intervals": {"status": "not_attached"},
            "provenance_watermark_result": {"status": "not_attached"},
            "limitations": limitations,
        },
        "support_artifacts": _support_artifacts(),
    }


def claim_consistency_markdown_lines(payload: JsonObject) -> list[str]:
    consistency = _consistency(payload)
    hashes = object_value(consistency.get("hashes"))
    evidence = object_value(consistency.get("evidence"))
    lines = [
        "",
        "## Claim Consistency",
        "",
        f"- Claim level: `{consistency.get('claim_level', '')}`",
        f"- Verdict: `{consistency.get('verdict_label', '')}`",
        f"- Confidence: `{consistency.get('confidence', '')}`",
        f"- Why not stronger: {'; '.join(string_list(consistency.get('why_not_stronger'))[:6])}",
        f"- Missing evidence: {'; '.join(string_list(consistency.get('missing_evidence'))[:8])}",
        "",
        "### Hashes and Output Fingerprints",
        "",
        f"- File SHA-256: `{hashes.get('file_sha256', '')}`",
        f"- Normalized analysis hash: `{hashes.get('normalized_analysis_hash', '')}`",
        f"- Frame extraction hash: `{hashes.get('frame_extraction_hash', '')}`",
        f"- Audio extraction hash: `{hashes.get('audio_extraction_hash', '')}`",
        f"- Report hash: `{hashes.get('report_hash', '')}`",
        f"- Output fingerprints: `{_inline_json(hashes.get('output_fingerprints', {}))}`",
        "",
        "### Evidence Consistency",
        "",
    ]
    for key in ("metadata", "timeline", "model_outputs", "thresholds", "confidence_intervals", "provenance_watermark_result"):
        lines.append(f"- {key}: `{_inline_json(evidence.get(key, {}))}`")
    lines.extend(["", "### Support And Calibration Artifacts", ""])
    for row in object_rows(consistency.get("support_artifacts")):
        lines.append(f"- `{row.get('name', '')}`: `{row.get('role', '')}`, final verdict `{row.get('final_verdict', False)}`")
    return lines


def claim_consistency_html(payload: JsonObject) -> str:
    consistency = _consistency(payload)
    hashes = object_value(consistency.get("hashes"))
    evidence = object_value(consistency.get("evidence"))
    missing = escape("; ".join(string_list(consistency.get("missing_evidence"))[:8]))
    why = escape("; ".join(string_list(consistency.get("why_not_stronger"))[:6]))
    support = "".join(
        f"<li><code>{escape(str(row.get('name', '')))}</code>: {escape(str(row.get('role', '')))}, "
        f"final verdict <code>{escape(str(row.get('final_verdict', False)))}</code></li>"
        for row in object_rows(consistency.get("support_artifacts"))
    )
    return (
        "<section class=\"claim-consistency\">"
        "<h2>Claim Consistency</h2>"
        f"<p><strong>Claim level:</strong> <code>{escape(str(consistency.get('claim_level', '')))}</code></p>"
        f"<p><strong>Verdict:</strong> <code>{escape(str(consistency.get('verdict_label', '')))}</code></p>"
        f"<p><strong>Why not stronger:</strong> {why}</p>"
        f"<p><strong>Missing evidence:</strong> {missing}</p>"
        "<h3>Hashes and output fingerprints</h3>"
        f"<p><strong>File SHA-256:</strong> <code>{escape(str(hashes.get('file_sha256', '')))}</code></p>"
        f"<p><strong>Normalized analysis hash:</strong> <code>{escape(str(hashes.get('normalized_analysis_hash', '')))}</code></p>"
        f"<p><strong>Frame extraction hash:</strong> <code>{escape(str(hashes.get('frame_extraction_hash', '')))}</code></p>"
        f"<p><strong>Audio extraction hash:</strong> <code>{escape(str(hashes.get('audio_extraction_hash', '')))}</code></p>"
        f"<p><strong>Report hash:</strong> <code>{escape(str(hashes.get('report_hash', '')))}</code></p>"
        f"<p><strong>Output fingerprints:</strong> <code>{escape(_inline_json(hashes.get('output_fingerprints', {})))}</code></p>"
        "<h3>Evidence consistency</h3>"
        f"<pre>{escape(_inline_json(evidence))}</pre>"
        f"<h3>Support and calibration artifacts</h3><ul>{support}</ul>"
        "</section>"
    )


def _consistency(payload: JsonObject) -> JsonObject:
    existing = object_value(payload.get("claim_consistency"))
    if existing:
        return existing
    return build_claim_consistency(payload)


def _claim_level(payload: JsonObject) -> str:
    boundary = object_value(payload.get("claim_boundary"))
    strength = object_value(payload.get("claim_strength"))
    verdict = object_value(payload.get("verdict"))
    return str(boundary.get("claim_strength_level") or strength.get("level") or payload.get("claim_level") or verdict.get("claim_level") or "L0")


def _claim_label(payload: JsonObject) -> str:
    boundary = object_value(payload.get("claim_boundary"))
    strength = object_value(payload.get("claim_strength"))
    return str(boundary.get("claim_strength_label") or strength.get("label_ko") or "")


def _why_not_stronger(payload: JsonObject) -> list[str]:
    boundary = object_value(payload.get("claim_boundary"))
    strength = object_value(payload.get("claim_strength"))
    verdict = object_value(payload.get("verdict"))
    values = string_list(boundary.get("why_not_stronger")) + string_list(strength.get("blockers")) + string_list(verdict.get("why_not_stronger"))
    return _dedupe(values)


def _missing_evidence(payload: JsonObject, rows: list[JsonObject], why_not: list[str]) -> list[str]:
    boundary = object_value(payload.get("claim_boundary"))
    missing = [f"unsupported lane: {lane}" for lane in string_list(boundary.get("unsupported_lanes"))]
    missing.extend(f"sample-only lane: {lane}" for lane in string_list(boundary.get("sample_only_lanes")))
    if not _has_verified_provenance(rows):
        missing.append("verified provenance/watermark gate")
    if not _has_attached_confidence(rows):
        missing.append("held-out confidence interval")
    if not _has_benchmark_threshold(rows):
        missing.append("held-out benchmark threshold gate")
    if not boundary:
        missing.append("well-formed claim boundary gate")
    missing.extend(why_not)
    return _dedupe(missing)


def _strong_claim_gates(payload: JsonObject, rows: list[JsonObject], level: str) -> list[str]:
    if level not in STRONG_LEVELS:
        return []
    threshold = str(_first_threshold(rows) or object_value(payload.get("verdict")).get("threshold", ""))
    gates = [
        f"benchmark threshold gate satisfied at threshold {threshold}",
        "held-out confidence interval gate attached",
        "provenance/watermark gate verified",
    ]
    return gates


def _hashes(payload: JsonObject, rows: list[JsonObject]) -> JsonObject:
    target = object_value(payload.get("target"))
    return {
        "file_sha256": str(target.get("sha256") or _first_text(rows, "sha256")),
        "normalized_analysis_hash": _stable_hash({"claim": _claim_level(payload), "rows": rows, "verdict": payload.get("verdict", {})}),
        "frame_extraction_hash": _extraction_hash(rows, "video"),
        "audio_extraction_hash": _extraction_hash(rows, "audio"),
        "report_hash": _report_hash(payload),
        "output_fingerprints": object_value(payload.get("output_fingerprints")),
    }


def _evidence(payload: JsonObject, rows: list[JsonObject]) -> JsonObject:
    return {
        "metadata": {"states": [object_value(row.get("metadata_provenance_state")) for row in rows]},
        "timeline": {"extraction_logs": [object_value(row.get("extraction_log")) for row in rows]},
        "model_outputs": {"scores": [object_value(row.get("model_lane_scores")) for row in rows]},
        "thresholds": {"rows": [object_value(row.get("thresholds")) for row in rows]},
        "confidence_intervals": {"rows": [object_value(row.get("confidence_interval")) for row in rows]},
        "provenance_watermark_result": _provenance(rows),
        "limitations": string_list(payload.get("limitations"))[:10] or [item for row in rows for item in string_list(row.get("limitations"))][:10],
    }


def _support_artifacts() -> list[JsonObject]:
    return [{"name": name, "role": role, "final_verdict": False} for name, role in SUPPORT_ARTIFACTS]


def _provenance(rows: list[JsonObject]) -> JsonObject:
    statuses = [str(object_value(row.get("metadata_provenance_state")).get("provenance_status", "missing")) for row in rows]
    return {"status": "verified" if "verified" in statuses else "missing_or_inconclusive", "observed_statuses": _dedupe(statuses)}


def _has_verified_provenance(rows: list[JsonObject]) -> bool:
    return any(str(object_value(row.get("metadata_provenance_state")).get("provenance_status")) == "verified" for row in rows)


def _has_attached_confidence(rows: list[JsonObject]) -> bool:
    return any(str(object_value(row.get("confidence_interval")).get("status")) not in {"", "not_attached"} for row in rows)


def _has_benchmark_threshold(rows: list[JsonObject]) -> bool:
    return any("benchmark" in str(object_value(row.get("thresholds")).get("threshold_source", "")).lower() for row in rows)


def _first_threshold(rows: list[JsonObject]) -> object:
    for row in rows:
        threshold = object_value(row.get("thresholds")).get("case_threshold")
        if threshold is not None:
            return threshold
    return ""


def _first_text(rows: list[JsonObject], key: str) -> str:
    for row in rows:
        value = str(row.get(key, "")).strip()
        if value:
            return value
    return ""


def _extraction_hash(rows: list[JsonObject], media_kind: str) -> str:
    logs = [object_value(row.get("extraction_log")) for row in rows if str(row.get("media_kind", "")) == media_kind or object_value(row.get("extraction_log")).get(f"{media_kind}_row_observed")]
    return _stable_hash(logs) if logs else ""


def _report_hash(payload: JsonObject) -> str:
    scrubbed = {key: value for key, value in payload.items() if key not in {"claim_consistency", "output_fingerprints", "loaded_from"}}
    return _stable_hash(scrubbed)


def _stable_hash(value: object) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _inline_json(value: object) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = value.strip()
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result
