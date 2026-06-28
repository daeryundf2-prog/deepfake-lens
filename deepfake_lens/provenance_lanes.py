from __future__ import annotations

import json
from typing import Final

from .json_types import JsonObject, object_value


PROVENANCE_STATUS_VERSION: Final = "provenance-status-vocabulary-v1"
PROVENANCE_STATUS_VOCABULARY: Final = (
    "verified_synthetic",
    "verified_camera_or_edit_history",
    "present_unverified",
    "missing",
    "verifier_unavailable",
    "conflict",
)


def canonical_provenance_status(payload: JsonObject) -> str:
    status = str(payload.get("status") or "missing")
    report_state = str(payload.get("report_state") or "")
    synthetic = bool(payload.get("synthetic_media_likely"))
    c2pa = object_value(payload.get("c2pa_verification"))
    watermark = object_value(payload.get("watermark_verification"))
    if _has_status_conflict(status, c2pa, watermark):
        return "conflict"
    if status == "verified" and synthetic:
        return "verified_synthetic"
    if status == "verified":
        return "verified_camera_or_edit_history"
    if report_state == "provenance_verifier_unavailable" or status in {"unsupported", "timeout", "error"}:
        return "verifier_unavailable"
    if status == "present_unverified":
        return "present_unverified"
    return "missing"


def provenance_status_contract(canonical_status: str) -> JsonObject:
    return {
        "canonical_status": canonical_status,
        "status_vocabulary_version": PROVENANCE_STATUS_VERSION,
        "status_vocabulary": list(PROVENANCE_STATUS_VOCABULARY),
        "absence_interpretation": "inconclusive" if canonical_status in {"missing", "verifier_unavailable"} else "not_absent",
        "human_authentic_inference_allowed": False,
    }


def build_provenance_lanes(
    *,
    signals: list[dict[str, object]],
    c2pa_verification: dict[str, object],
    watermark_verification: dict[str, object],
    official_verifiers_requested: bool,
    watermark_command_configured: bool,
) -> dict[str, object]:
    lanes = {
        "c2pa_content_credentials": _c2pa_lane(c2pa_verification, official_verifiers_requested=official_verifiers_requested),
        "provider_watermark": _watermark_lane(watermark_verification, watermark_command_configured=watermark_command_configured),
        "absence": _absence_lane(),
    }
    slots = {
        "synthid": _provider_slot("synthid", signals, watermark_verification),
        "openai_public_provenance": _provider_slot("openai", signals, watermark_verification),
        "gemini_synthid": _provider_slot("gemini", signals, watermark_verification),
        "future_official_verifier": _future_provider_slot(),
    }
    return {
        "report_state": _report_state(lanes, slots, signals),
        "provenance_evidence_lanes": lanes,
        "provider_provenance_slots": slots,
    }


def _c2pa_lane(result: dict[str, object], *, official_verifiers_requested: bool) -> dict[str, object]:
    status = str(result.get("status", "not_attempted"))
    trust_status = str(result.get("trusted_signer_status", "unknown"))
    verified_artifact = _verified_artifact_present(result)
    trusted = status == "verified" and trust_status == "trusted" and verified_artifact
    state = "provenance_verified" if trusted else _non_verified_state(status, official_verifiers_requested=official_verifiers_requested)
    return {
        "state": state,
        "verified": trusted,
        "claim_ceiling": "L5" if trusted else "source_hint" if state == "provenance_present_but_untrusted" else "none",
        "verifier": result.get("verifier", "c2patool"),
        "status": status,
        "manifest_validation": result.get("manifest_validation", {}),
        "json_summary": result.get("json_summary", {}),
        "trusted_signer_status": trust_status,
        "signer": result.get("signer", ""),
        "signer_trust_limitations": result.get("signer_trust_limitations", []),
        "absence_limitation": result.get("absence_limitation", "c2pa_absence_is_not_human_origin_proof"),
    }


def _watermark_lane(result: dict[str, object], *, watermark_command_configured: bool) -> dict[str, object]:
    status = str(result.get("status", "not_attempted"))
    verified = status == "verified" and _verified_artifact_present(result)
    state = "provenance_verified" if verified else _non_verified_state(status, official_verifiers_requested=watermark_command_configured)
    return {
        "state": state,
        "verified": verified,
        "claim_ceiling": "L5" if verified else "source_hint" if state == "provenance_present_but_untrusted" else "none",
        "verifier": result.get("verifier", "watermark"),
        "status": status,
        "provider_scope": result.get("provider_scope", "provider_watermark"),
        "json_summary": result.get("json_summary", {}),
        "absence_limitation": result.get("absence_limitation", "watermark_absence_is_not_human_origin_proof"),
    }


def _provider_slot(marker: str, signals: list[dict[str, object]], watermark: dict[str, object]) -> dict[str, object]:
    verifier_text = _normalized_json(watermark)
    has_verified_artifact = str(watermark.get("status", "")) == "verified" and marker in verifier_text and _verified_artifact_present(watermark)
    has_untrusted_hint = any(marker in _normalized_json(signal) for signal in signals)
    state = "provenance_verified" if has_verified_artifact else "provenance_present_but_untrusted" if has_untrusted_hint else "no_provenance_found"
    return {
        "state": state,
        "verified": has_verified_artifact,
        "claim_ceiling": "L5" if has_verified_artifact else "source_hint" if has_untrusted_hint else "none",
        "requires_operator_supplied_verifier_artifact": True,
        "absence_limitation": f"{marker}_absence_is_not_human_origin_proof",
    }


def _future_provider_slot() -> dict[str, object]:
    return {
        "state": "no_provenance_found",
        "verified": False,
        "claim_ceiling": "none",
        "requires_operator_supplied_verifier_artifact": True,
        "absence_limitation": "future_verifier_absence_is_not_human_origin_proof",
    }


def _absence_lane() -> dict[str, object]:
    return {
        "state": "no_provenance_found",
        "verified": False,
        "claim_ceiling": "none",
        "human_authentic_inference_allowed": False,
        "limitation": "Missing provenance or watermark evidence is not proof of human or camera origin.",
    }


def _report_state(lanes: dict[str, dict[str, object]], slots: dict[str, dict[str, object]], signals: list[dict[str, object]]) -> str:
    rows = [*lanes.values(), *slots.values()]
    if any(row.get("state") == "provenance_verified" for row in rows):
        return "provenance_verified"
    if any(row.get("state") == "provenance_present_but_untrusted" for row in rows) or signals:
        return "provenance_present_but_untrusted"
    if any(row.get("state") == "provenance_verifier_unavailable" for row in rows):
        return "provenance_verifier_unavailable"
    return "no_provenance_found"


def _has_status_conflict(status: str, c2pa: JsonObject, watermark: JsonObject) -> bool:
    if status in {"tampered", "stripped"}:
        return True
    c2pa_status = str(c2pa.get("status") or "")
    watermark_status = str(watermark.get("status") or "")
    if c2pa_status in {"tampered", "stripped"} or watermark_status == "tampered":
        return True
    c2pa_scope = str(c2pa.get("digital_source_type") or "").lower()
    watermark_detected = watermark_status == "verified" and bool(watermark.get("detected", True))
    return watermark_detected and _camera_or_edit_scope(c2pa_scope)


def _non_verified_state(status: str, *, official_verifiers_requested: bool) -> str:
    if status in {"verified", "tampered", "stripped", "present_unverified"}:
        return "provenance_present_but_untrusted"
    if status in {"unsupported", "timeout", "error", "parse_error"} and official_verifiers_requested:
        return "provenance_verifier_unavailable"
    return "no_provenance_found"


def _camera_or_edit_scope(value: str) -> bool:
    return any(marker in value for marker in ("camera", "capture", "edit", "human"))


def _verified_artifact_present(result: dict[str, object]) -> bool:
    return bool(result.get("attempted", False)) and len(str(result.get("raw_output_sha256", ""))) == 64


def _normalized_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).lower()
