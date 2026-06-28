from __future__ import annotations

from html import escape

from .json_types import JsonObject, int_value, object_rows, object_value, string_list

EVIDENCE_BASIS_SUMMARY_VERSION = "deepfake-lens-evidence-basis-summary-v1"


def build_evidence_basis_summary(payload: JsonObject) -> JsonObject:
    rows = object_rows(payload.get("file_evidence"))
    threshold = _threshold_and_calibration(payload, rows)
    provenance = _provenance(rows)
    return {
        "version": EVIDENCE_BASIS_SUMMARY_VERSION,
        "basis": {
            "hash": _hash_basis(payload, rows),
            "metadata_provenance": _metadata_provenance(rows),
            "pixel_model_score": _pixel_model_score(payload, rows),
            "threshold_and_calibration": threshold,
            "provenance": provenance,
            "source_hint": _source_hint(payload, rows),
            "video_audio_sample_coverage": _sample_coverage(payload, rows),
            "limitations": string_list(payload.get("limitations"))[:8],
        },
        "what_this_does_not_prove": [
            "This is not legal proof or final forensic truth.",
            "This does not identify a specific source or provider unless the source claim policy allows it.",
            "This does not prove every video frame or audio segment was manipulated.",
            "This does not prove authenticity when no suspicious signal is observed.",
        ],
        "threshold_and_calibration": threshold,
        "provenance": provenance,
    }


def evidence_basis_markdown_lines(payload: JsonObject) -> list[str]:
    summary = object_value(payload.get("evidence_basis_summary"))
    basis = object_value(summary.get("basis"))
    threshold = object_value(basis.get("threshold_and_calibration"))
    provenance = object_value(basis.get("provenance"))
    source = object_value(basis.get("source_hint"))
    coverage = object_value(basis.get("video_audio_sample_coverage"))
    lines = [
        "",
        "## Threshold and calibration",
        "",
        f"- Threshold: `{threshold.get('threshold', '')}`",
        f"- Threshold source: `{threshold.get('threshold_source', '')}`",
        f"- Calibration status: {threshold.get('calibration_status', '')}",
        f"- Held-out status: `{threshold.get('heldout_status', '')}`",
        "",
        "## Provenance",
        "",
        f"- Status: `{provenance.get('status', '')}`",
        f"- Verified provenance rows: `{provenance.get('verified_count', 0)}`",
        f"- Missing or inconclusive rows: `{provenance.get('missing_or_inconclusive_count', 0)}`",
        f"- Metadata/provenance state: `{basis.get('metadata_provenance', {})}`",
        f"- Source hint policy: `{source.get('claim_type', '')}`",
        f"- Source hint: `{source.get('status', '')}` {source.get('label', source.get('reason', ''))}",
        f"- Video/audio coverage: `{coverage}`",
        "",
        "## What this does not prove",
        "",
    ]
    lines.extend(f"- {item}" for item in string_list(summary.get("what_this_does_not_prove")))
    return lines


def evidence_basis_html(payload: JsonObject) -> str:
    summary = object_value(payload.get("evidence_basis_summary"))
    basis = object_value(summary.get("basis"))
    threshold = object_value(basis.get("threshold_and_calibration"))
    provenance = object_value(basis.get("provenance"))
    source = object_value(basis.get("source_hint"))
    coverage = object_value(basis.get("video_audio_sample_coverage"))
    not_proven = "".join(f"<li>{escape(item)}</li>" for item in string_list(summary.get("what_this_does_not_prove")))
    return (
        "<section class=\"evidence-basis-summary\">"
        "<h2>Threshold and calibration</h2>"
        f"<p><strong>Threshold:</strong> <code>{escape(str(threshold.get('threshold', '')))}</code></p>"
        f"<p><strong>Threshold source:</strong> <code>{escape(str(threshold.get('threshold_source', '')))}</code></p>"
        f"<p><strong>Calibration status:</strong> {escape(str(threshold.get('calibration_status', '')))}</p>"
        f"<p><strong>Held-out status:</strong> <code>{escape(str(threshold.get('heldout_status', '')))}</code></p>"
        "<h2>Provenance</h2>"
        f"<p><strong>Status:</strong> <code>{escape(str(provenance.get('status', '')))}</code></p>"
        f"<p><strong>Verified provenance rows:</strong> {escape(str(provenance.get('verified_count', 0)))}</p>"
        f"<p><strong>Missing or inconclusive rows:</strong> {escape(str(provenance.get('missing_or_inconclusive_count', 0)))}</p>"
        f"<p><strong>Metadata/provenance state:</strong> <code>{escape(str(basis.get('metadata_provenance', {})))}</code></p>"
        f"<p><strong>Source hint policy:</strong> <code>{escape(str(source.get('claim_type', '')))}</code></p>"
        f"<p><strong>Source hint:</strong> <code>{escape(str(source.get('status', '')))}</code> {escape(str(source.get('label', source.get('reason', ''))))}</p>"
        f"<p><strong>Video/audio coverage:</strong> <code>{escape(str(coverage))}</code></p>"
        "<h2>What this does not prove</h2>"
        f"<ul>{not_proven}</ul>"
        "</section>"
    )


def _hash_basis(payload: JsonObject, rows: list[JsonObject]) -> str:
    target = object_value(payload.get("target"))
    target_hash = str(target.get("sha256", "")).strip()
    if target_hash:
        return target_hash
    hashes = [str(row.get("sha256", "")).strip() for row in rows if str(row.get("sha256", "")).strip()]
    return ",".join(hashes[:8])


def _metadata_provenance(rows: list[JsonObject]) -> JsonObject:
    states: dict[str, int] = {}
    for row in rows:
        state = str(object_value(row.get("metadata_provenance_state")).get("state", "not_observed"))
        states[state] = states.get(state, 0) + 1
    return {"states": states, "absence_is_inconclusive": True}


def _pixel_model_score(payload: JsonObject, rows: list[JsonObject]) -> JsonObject:
    verdict = object_value(payload.get("verdict"))
    lane_rows = [object_value(row.get("model_lane_scores")) for row in rows]
    scores = [int_value(score) for lane in lane_rows for score in (lane.get("scan_score"), lane.get("pixel_score"), lane.get("external_model_score")) if score is not None]
    return {
        "case_score": verdict.get("score", 0),
        "max_observed_score": max(scores, default=int_value(verdict.get("score"))),
        "score_count": len(scores),
        "model_only": False,
    }


def _threshold_and_calibration(payload: JsonObject, rows: list[JsonObject]) -> JsonObject:
    analysis = object_value(payload.get("analysis"))
    threshold_sources = _threshold_sources(rows)
    confidence = _first_confidence_interval(rows)
    heldout_status = str(confidence.get("status", "not_attached"))
    if heldout_status == "not_attached":
        calibration = "held-out calibration is not attached; this case uses a local report threshold only"
    else:
        calibration = f"held-out calibration attached with status={heldout_status}"
    return {
        "threshold": analysis.get("threshold", _first_threshold(rows)),
        "threshold_source": threshold_sources[0] if threshold_sources else "case_report_parameter",
        "threshold_sources": threshold_sources,
        "calibration_status": calibration,
        "heldout_status": heldout_status,
        "confidence_interval": confidence,
    }


def _provenance(rows: list[JsonObject]) -> JsonObject:
    verified = 0
    missing = 0
    states: list[str] = []
    for row in rows:
        state = object_value(row.get("metadata_provenance_state"))
        status = str(state.get("provenance_status", "missing"))
        states.append(status)
        if status == "verified" or state.get("state") == "provenance_verified":
            verified += 1
        else:
            missing += 1
    if verified:
        status = "verified_provenance_observed"
    elif rows:
        status = "missing_or_inconclusive"
    else:
        status = "not_available"
    return {
        "status": status,
        "verified_count": verified,
        "missing_or_inconclusive_count": missing,
        "observed_statuses": _dedupe(states),
    }


def _source_hint(payload: JsonObject, rows: list[JsonObject]) -> JsonObject:
    policy = object_value(object_value(payload.get("claim_policy")).get("source_claim_policy"))
    allowed = bool(policy.get("source_attribution_allowed") or policy.get("exact_generator_claim_allowed"))
    for row in rows:
        hints = object_value(row.get("source_hints"))
        label = str(hints.get("label", "")).strip()
        if label:
            return {
                "status": "hint",
                "label": label,
                "claim_type": "source_attribution" if allowed else "hint_only",
                "policy_allows_specific_source": allowed,
            }
    return {
        "status": "abstained",
        "reason": "source gate or open-set evidence is insufficient",
        "claim_type": "source_attribution" if allowed else "hint_only",
        "policy_allows_specific_source": allowed,
    }


def _sample_coverage(payload: JsonObject, rows: list[JsonObject]) -> JsonObject:
    video = object_value(payload.get("video"))
    audio = object_value(payload.get("audio"))
    media_counts: dict[str, int] = {}
    for row in rows:
        kind = str(row.get("media_kind", "unknown"))
        media_counts[kind] = media_counts.get(kind, 0) + 1
    return {
        "media_counts": media_counts,
        "video_items": len(object_rows(object_value(video.get("report")).get("videos"))),
        "video_plan_count": video.get("plan_count", 0),
        "audio_items": len(object_rows(audio.get("top_items"))),
        "audio_summary": object_value(audio.get("summary")),
    }


def _threshold_sources(rows: list[JsonObject]) -> list[str]:
    values: list[str] = []
    for row in rows:
        source = str(object_value(row.get("thresholds")).get("threshold_source") or object_value(row.get("threshold_basis")).get("source", "")).strip()
        if source and source not in values:
            values.append(source)
    return values


def _first_threshold(rows: list[JsonObject]) -> object:
    for row in rows:
        threshold = object_value(row.get("thresholds")).get("case_threshold")
        if threshold is not None:
            return threshold
    return ""


def _first_confidence_interval(rows: list[JsonObject]) -> JsonObject:
    for row in rows:
        interval = object_value(row.get("confidence_interval"))
        if interval:
            return interval
    return {"status": "not_attached", "reason": "case report has no held-out confidence interval artifact"}


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result
