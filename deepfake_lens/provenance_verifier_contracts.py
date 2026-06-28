from __future__ import annotations

from typing import Final

from .json_types import JsonObject


VERIFIER_OUTPUT_STATUSES: Final = (
    "verified",
    "present_unverified",
    "tampered",
    "stripped",
    "missing",
    "unsupported",
    "parse_error",
    "error",
)
LOCAL_FILE_PRIVACY_CLASSIFICATION: Final = "local_file_path_only"
VERIFIER_PROFILE_KINDS: Final = (
    "local_command",
    "provider_scoped_external_verifier",
    "unsupported",
    "missing_tool",
    "conflicting_evidence",
)


def normalize_verifier_status(status: str) -> str:
    match status:
        case "verified" | "present_unverified" | "tampered" | "stripped" | "missing" | "unsupported" | "parse_error" | "error":
            return status
        case "timeout":
            return "error"
        case _:
            return "error"


def trust_anchor_config(kind: str, *, configured: bool = True) -> JsonObject:
    match kind:
        case "c2pa_trust":
            return {
                "mode": "verifier_default_trust_store",
                "configured": configured,
                "credentials_bundled": False,
                "remote_credentials_required": False,
            }
        case "provider_watermark":
            return {
                "mode": "operator_supplied_local_command",
                "configured": configured,
                "credentials_bundled": False,
                "remote_credentials_required": False,
            }
        case _:
            return {
                "mode": "unknown_local_verifier",
                "configured": configured,
                "credentials_bundled": False,
                "remote_credentials_required": False,
            }


def command_provenance(command: list[str], *, command_sha256: str, timeout_seconds: float, version_info: JsonObject) -> JsonObject:
    return {
        "executable": command[0] if command else "",
        "redacted_command": _redacted_command(command),
        "command_sha256": command_sha256,
        "argv_count": len(command),
        "timeout_seconds": timeout_seconds,
        "version_status": str(version_info.get("status", "")),
    }


def verifier_profile(
    *,
    kind: str,
    status: str,
    availability_status: str,
    configured: bool,
    requested: str,
) -> JsonObject:
    profile_kind = _profile_kind(kind=kind, status=status, availability_status=availability_status)
    provider_scoped = kind == "provider_watermark"
    return {
        "profile_kind": profile_kind,
        "profile_kind_vocabulary": list(VERIFIER_PROFILE_KINDS),
        "verifier_kind": kind,
        "requested": requested,
        "configured": configured,
        "offline_fixture_or_import_only_by_default": provider_scoped,
        "requires_operator_profile": provider_scoped,
        "live_provider_call_allowed": False,
        "fail_closed_when_unavailable": True,
        "availability_status": availability_status,
        "status": status,
    }


def missing_command_provenance(requested: str, *, command_sha256: str) -> JsonObject:
    return {
        "executable": requested,
        "redacted_command": [requested],
        "command_sha256": command_sha256,
        "argv_count": 1,
        "timeout_seconds": 0.0,
        "version_status": "not_attempted",
    }


def _redacted_command(command: list[str]) -> list[str]:
    return [str(part) if index == 0 else "<arg>" for index, part in enumerate(command)]


def _profile_kind(*, kind: str, status: str, availability_status: str) -> str:
    if availability_status == "not_available":
        return "missing_tool"
    if status == "unsupported":
        return "unsupported"
    if kind == "provider_watermark":
        return "provider_scoped_external_verifier"
    return "local_command"
