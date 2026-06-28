from __future__ import annotations

from typing import cast

from .provenance_verifier_contracts import LOCAL_FILE_PRIVACY_CLASSIFICATION, command_provenance, missing_command_provenance, normalize_verifier_status, trust_anchor_config, verifier_profile
from .provenance_verifier_payloads import hash_json, hash_text, verifier_scope_fields
from .provenance_verifier_summary import verifier_summary_fields


def watermark_config_error_result(*, status: str, availability_status: str, requested: str, limitation_code: str, reason: str) -> dict[str, object]:
    return _not_run_result(
        status=status,
        availability_status=availability_status,
        verifier="watermark",
        kind="provider_watermark",
        requested=requested,
        configured=False,
        limitation_code=limitation_code,
        reason=reason,
    )


def missing_verifier_result(verifier: str, kind: str, requested: str) -> dict[str, object]:
    return _not_run_result(
        status="unsupported",
        availability_status="not_available",
        verifier=verifier,
        kind=kind,
        requested=requested,
        configured=False,
        limitation_code="verifier_missing",
        reason=f"{requested} executable was not found or is not executable",
    )


def verifier_runtime_error_result(
    *,
    verifier: str,
    kind: str,
    command: list[str],
    command_sha256: str,
    timeout_seconds: float,
    version_info: dict[str, object],
    reason: str,
) -> dict[str, object]:
    parsed_version_info = dict_payload(version_info)
    return {
        "status": "error",
        "availability_status": "runtime_error",
        "available": False,
        "attempted": True,
        "verifier": verifier,
        "kind": kind,
        "command": redacted_command(command),
        "command_sha256": command_sha256,
        "raw_output_sha256": hash_text(""),
        "stdout_sha256": hash_text(""),
        "stderr_sha256": hash_text(""),
        "payload_sha256": hash_json({}),
        "timeout_status": "completed",
        "privacy_classification": LOCAL_FILE_PRIVACY_CLASSIFICATION,
        "trust_anchor_config": trust_anchor_config(kind),
        "verifier_profile": verifier_profile(
            kind=kind,
            status="error",
            availability_status="runtime_error",
            configured=True,
            requested=command[0] if command else verifier,
        ),
        "command_provenance": command_provenance(command, command_sha256=command_sha256, timeout_seconds=timeout_seconds, version_info=parsed_version_info),
        "limitation_code": "verifier_runtime_error",
        "reason": reason,
        "verifier_version": parsed_version_info,
    }


def verifier_result(
    status: str,
    *,
    verifier: str,
    kind: str,
    command: list[str],
    command_sha256: str,
    stdout: str,
    stderr: str,
    version_info: dict[str, object],
    returncode: int | None = None,
    payload: object = None,
    reason: str = "",
    timeout_seconds: float = 30.0,
    timeout_status: str = "completed",
    limitation_code: str = "",
) -> dict[str, object]:
    parsed_payload = dict_payload(payload)
    parsed_version_info = dict_payload(version_info)
    normalized_status = normalize_verifier_status(status)
    result: dict[str, object] = {
        "status": normalized_status,
        "availability_status": "available",
        "available": True,
        "attempted": True,
        "verifier": verifier,
        "kind": kind,
        "command": redacted_command(command),
        "command_sha256": command_sha256,
        "timeout_status": timeout_status,
        "timeout_seconds": timeout_seconds,
        "privacy_classification": LOCAL_FILE_PRIVACY_CLASSIFICATION,
        "trust_anchor_config": trust_anchor_config(kind),
        "verifier_profile": verifier_profile(
            kind=kind,
            status=normalized_status,
            availability_status="available",
            configured=True,
            requested=command[0] if command else verifier,
        ),
        "command_provenance": command_provenance(command, command_sha256=command_sha256, timeout_seconds=timeout_seconds, version_info=parsed_version_info),
        "raw_output_sha256": hash_text(f"{stdout}\n---stderr---\n{stderr}"),
        "stdout_sha256": hash_text(stdout),
        "stderr_sha256": hash_text(stderr),
        "payload_sha256": hash_json(parsed_payload),
        "payload": parsed_payload,
        "stdout_preview": stdout[:1200],
        "stderr_preview": stderr[:1200],
        "verifier_version": parsed_version_info,
    }
    if status != normalized_status:
        result["verifier_status_detail"] = status
    if returncode is not None:
        result["returncode"] = returncode
    if reason:
        result["reason"] = reason
    if limitation_code:
        result["limitation_code"] = limitation_code
    elif normalized_status == "error":
        result["limitation_code"] = "verifier_runtime_error"
    result.update(verifier_scope_fields(parsed_payload, kind=kind))
    result.update(verifier_summary_fields(parsed_payload, kind=kind, status=status if status == "tampered" else normalized_status))
    return result


def redacted_command(command: list[str]) -> list[str]:
    return [str(part) if index == 0 else "<arg>" for index, part in enumerate(command)]


def dict_payload(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in cast(dict[object, object], value).items()}


def _not_run_result(
    *,
    status: str,
    availability_status: str,
    verifier: str,
    kind: str,
    requested: str,
    configured: bool,
    limitation_code: str,
    reason: str,
) -> dict[str, object]:
    command_sha256 = hash_json([requested])
    return {
        "status": status,
        "availability_status": availability_status,
        "available": False,
        "attempted": False,
        "verifier": verifier,
        "kind": kind,
        "tool": requested,
        "command": [requested],
        "command_sha256": command_sha256,
        "raw_output_sha256": hash_text(""),
        "stdout_sha256": hash_text(""),
        "stderr_sha256": hash_text(""),
        "payload_sha256": hash_json({}),
        "timeout_status": "not_attempted",
        "privacy_classification": LOCAL_FILE_PRIVACY_CLASSIFICATION,
        "trust_anchor_config": trust_anchor_config(kind, configured=configured),
        "verifier_profile": verifier_profile(
            kind=kind,
            status=status,
            availability_status=availability_status,
            configured=configured,
            requested=requested,
        ),
        "command_provenance": missing_command_provenance(requested, command_sha256=command_sha256),
        "provider_scope": _provider_scope(kind),
        "trusted_signer_status": "unknown" if kind == "c2pa_trust" else "not_applicable",
        "absence_limitation": _absence_limitation(kind),
        "limitation_code": limitation_code,
        "reason": reason,
    }


def _provider_scope(kind: str) -> str:
    return "provider_watermark" if kind == "provider_watermark" else "c2pa_content_credentials"


def _absence_limitation(kind: str) -> str:
    return "watermark_absence_is_not_human_origin_proof" if kind == "provider_watermark" else "c2pa_absence_is_not_human_origin_proof"
