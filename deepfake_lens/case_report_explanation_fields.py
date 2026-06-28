from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Final

from .json_types import JsonObject, object_rows, object_value, string_list

REASON_CODE_TAXONOMY: Final[tuple[JsonObject, ...]] = (
    {"code": "pixel_model_anomaly", "label": "Pixel/model anomaly", "meaning": "Image model or pixel statistics produced a suspicious or review-worthy signal."},
    {"code": "face_manipulation", "label": "Face manipulation", "meaning": "Face/video specialist evidence indicates swap, reenactment, or talking-face manipulation risk."},
    {"code": "video_temporal_anomaly", "label": "Video temporal anomaly", "meaning": "Frame or temporal consistency evidence indicates suspicious video behavior."},
    {"code": "audio_spoof_signal", "label": "Audio spoof signal", "meaning": "Audio anti-spoof lane produced a suspicious or review-worthy signal."},
    {"code": "metadata_timeline_conflict", "label": "Metadata timeline conflict", "meaning": "Metadata, filesystem, or timeline evidence conflicts with a clean-origin story."},
    {"code": "provenance_verified", "label": "Provenance verified", "meaning": "Trusted provenance or watermark verifier produced a positive local artifact."},
    {"code": "provenance_missing", "label": "Provenance missing", "meaning": "No trusted provenance or watermark verifier artifact is attached; origin remains inconclusive."},
    {"code": "source_abstained", "label": "Source abstained", "meaning": "Generator/source naming is withheld because the source gate or open-set evidence is insufficient."},
)


def enrich_file_evidence(payload: JsonObject) -> None:
    scan_rows = _scan_rows(payload)
    video_rows = _path_index(object_rows(object_value(object_value(payload.get("video")).get("report")).get("videos")))
    audio_rows = _path_index(object_rows(object_value(payload.get("audio")).get("top_items")))
    claim_strength = object_value(payload.get("claim_strength"))
    confidence_interval = _confidence_interval(payload)
    rows: list[JsonObject] = []
    for row in object_rows(payload.get("file_evidence")):
        enriched = dict(row)
        key = _row_key(row)
        scan_row = scan_rows.get(key, {})
        video_row = video_rows.get(key, {})
        audio_row = audio_rows.get(key, {})
        enriched["normalized_hash"] = _normalized_hash(row)
        enriched["extraction_log"] = _extraction_log(row, scan_row, video_row, audio_row)
        enriched["metadata_provenance_state"] = _metadata_provenance_state(scan_row)
        enriched["model_lane_scores"] = _model_lane_scores(scan_row, video_row, audio_row)
        enriched["thresholds"] = _thresholds(row)
        enriched["calibration_version"] = str(claim_strength.get("version", "calibration_not_attached"))
        enriched["confidence_interval"] = confidence_interval
        enriched["source_hints"] = _source_hints(scan_row)
        enriched["reason_codes"] = _reason_codes(row, scan_row, video_row, audio_row)
        rows.append(enriched)
    payload["file_evidence"] = rows


def _reason_codes(row: JsonObject, scan_row: JsonObject, video_row: JsonObject, audio_row: JsonObject) -> list[str]:
    media_kind = str(row.get("media_kind", ""))
    classes = set(string_list(row.get("evidence_classes")))
    codes: list[str] = []
    if media_kind == "image" and classes.intersection({"ai_generated", "review_needed"}):
        codes.append("pixel_model_anomaly")
    if "manipulated" in classes and media_kind == "video":
        codes.append("face_manipulation")
    if video_row or media_kind == "video":
        codes.append("video_temporal_anomaly")
    if audio_row or media_kind == "audio":
        codes.append("audio_spoof_signal")
    if "metadata_anomaly" in classes:
        codes.append("metadata_timeline_conflict")
    provenance_state = _metadata_provenance_state(scan_row)
    if provenance_state.get("state") == "provenance_verified":
        codes.append("provenance_verified")
    else:
        codes.append("provenance_missing")
    if object_value(_source_hints(scan_row)).get("status") == "abstained":
        codes.append("source_abstained")
    return _dedupe(codes)


def _metadata_provenance_state(scan_row: JsonObject) -> JsonObject:
    result = object_value(scan_row.get("result"))
    provenance = object_value(result.get("content_provenance"))
    status = str(provenance.get("status", "missing"))
    verified = status == "verified"
    metadata_signal = _has_metadata_signal(result)
    return {
        "state": "provenance_verified" if verified else "metadata_signal_observed" if metadata_signal else "provenance_missing",
        "provenance_status": status,
        "metadata_signal_observed": metadata_signal,
        "absence_is_inconclusive": not verified,
    }


def _model_lane_scores(scan_row: JsonObject, video_row: JsonObject, audio_row: JsonObject) -> JsonObject:
    result = object_value(scan_row.get("result"))
    pixel = object_value(result.get("pixel_analysis"))
    model = object_value(result.get("model_analysis"))
    temporal = object_value(video_row.get("temporal_motion"))
    return {
        "scan_score": result.get("score"),
        "pixel_score": pixel.get("score"),
        "external_model_score": model.get("score"),
        "video_score": video_row.get("score"),
        "temporal_motion_score": temporal.get("score", video_row.get("temporal_motion_score")),
        "audio_score": audio_row.get("score"),
    }


def _thresholds(row: JsonObject) -> JsonObject:
    threshold_basis = object_value(row.get("threshold_basis"))
    return {
        "case_threshold": threshold_basis.get("threshold"),
        "threshold_source": threshold_basis.get("source", ""),
        "pixel_mode": threshold_basis.get("pixel_mode", ""),
    }


def _confidence_interval(payload: JsonObject) -> JsonObject:
    claim_strength = object_value(payload.get("claim_strength"))
    metrics = object_value(claim_strength.get("metrics"))
    interval = object_value(metrics.get("confidence_interval"))
    if interval:
        return interval
    return {"status": "not_attached", "reason": "case report has no held-out confidence interval artifact"}


def _source_hints(scan_row: JsonObject) -> JsonObject:
    result = object_value(scan_row.get("result"))
    source_guess = object_value(result.get("source_guess"))
    model = object_value(result.get("model_analysis"))
    label = str(result.get("source_attribution_label") or source_guess.get("label") or "").strip()
    matches = object_rows(model.get("source_top_matches"))
    if label:
        return {"status": "hint", "label": label, "top_matches": matches[:3]}
    reason = str(model.get("source_unknown_reason", "source gate or open-set evidence is insufficient"))
    return {"status": "abstained", "reason": reason}


def _extraction_log(row: JsonObject, scan_row: JsonObject, video_row: JsonObject, audio_row: JsonObject) -> JsonObject:
    return {
        "media_kind": row.get("media_kind", ""),
        "scan_row_observed": bool(scan_row),
        "video_row_observed": bool(video_row),
        "audio_row_observed": bool(audio_row),
        "source": "case_report_artifact_compaction",
    }


def _scan_rows(payload: JsonObject) -> dict[str, JsonObject]:
    return _path_index(object_rows(object_value(payload.get("scan")).get("top_items")))


def _path_index(rows: list[JsonObject]) -> dict[str, JsonObject]:
    index: dict[str, JsonObject] = {}
    for row in rows:
        path = str(row.get("path") or row.get("video_path") or row.get("audio_path") or "")
        if path:
            index[path] = row
            index[Path(path).name] = row
    return index


def _row_key(row: JsonObject) -> str:
    return Path(str(row.get("relative_path") or row.get("path") or "")).name


def _normalized_hash(row: JsonObject) -> str:
    raw = json.dumps(
        {
            "schema": "case-normalized-hash-v1",
            "sha256": row.get("sha256", ""),
            "size_bytes": row.get("size_bytes", 0),
            "media_kind": row.get("media_kind", ""),
        },
        ensure_ascii=False,
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _has_metadata_signal(result: JsonObject) -> bool:
    for signal in object_rows(result.get("signals")):
        title = str(signal.get("title", "")).lower()
        if "metadata" in title or "메타데이터" in title:
            return True
    return False


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result
