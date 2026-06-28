from __future__ import annotations

from typing import cast

from .provenance_verifier_payloads import flatten_json


def verifier_summary_fields(payload: object, *, kind: str, status: str) -> dict[str, object]:
    flattened = flatten_json(payload)
    fields: dict[str, object] = {"json_summary": _json_summary(flattened, kind=kind)}
    if kind == "c2pa_trust":
        fields["manifest_validation"] = _manifest_validation(payload, flattened, status=status)
        fields["signer_trust_limitations"] = _signer_trust_limitations(flattened, status=status)
    return fields


def _json_summary(flattened: dict[str, object], *, kind: str) -> dict[str, object]:
    if kind == "provider_watermark":
        return {
            "provider": _first_string(flattened, ("provider", "watermark_provider", "detector", "tool", "verifier")),
            "model": _first_string(flattened, ("model", "generator_model", "tool_or_model", "claim_generator")),
            "status": _first_string(flattened, ("status", "result")),
        }
    return {
        "claim_generator": _first_string(flattened, ("claim_generator", "manifest.claim_generator", "generator", "software_agent")),
        "digital_source_type": _first_string(flattened, ("digital_source_type", "digitalSourceType", "source_type")),
        "signer": _first_string(flattened, ("signer", "issuer", "certificate.subject", "claim_signer")),
        "trust_status": _trusted_signer_status(flattened),
        "status": _first_string(flattened, ("status", "verification_status")),
    }


def _manifest_validation(payload: object, flattened: dict[str, object], *, status: str) -> dict[str, object]:
    validation = _raw_validation_status(payload)
    has_errors = _validation_has_errors(validation)
    if has_errors or status == "tampered":
        validation_status = "invalid"
    elif status == "verified":
        validation_status = "valid"
    elif status in {"missing", "unsupported", "not_attempted"}:
        validation_status = "not_found"
    else:
        validation_status = "unknown"
    return {
        "status": validation_status,
        "manifest_present": _manifest_present(flattened),
        "validation_status": _compact_value(validation),
    }


def _signer_trust_limitations(flattened: dict[str, object], *, status: str) -> list[str]:
    limitations: list[str] = []
    trust_status = _trusted_signer_status(flattened)
    signer = _first_string(flattened, ("signer", "issuer", "certificate.subject", "claim_signer"))
    if trust_status != "trusted":
        limitations.append("trust_chain_not_confirmed")
    if not signer:
        limitations.append("signer_identity_not_confirmed")
    if status != "verified":
        limitations.append("verifier_status_not_verified")
    return limitations


def _raw_validation_status(payload: object) -> object:
    if isinstance(payload, dict):
        typed_payload = cast(dict[object, object], payload)
        for key in ("validation_status", "validationStatus", "validation"):
            if key in typed_payload:
                return typed_payload[key]
    return None


def _validation_has_errors(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, list):
        return len(cast(list[object], value)) > 0
    if isinstance(value, dict):
        return bool(cast(dict[object, object], value))
    normalized = str(value).strip().lower()
    return normalized not in {"", "[]", "ok", "valid", "none"}


def _manifest_present(flattened: dict[str, object]) -> bool:
    return any(key.startswith("manifest") or key in {"claim_generator", "digital_source_type", "digitalSourceType"} for key in flattened)


def _compact_value(value: object) -> object:
    if isinstance(value, list):
        return cast(list[object], value)[:10]
    if isinstance(value, dict):
        return {str(key): item for key, item in list(cast(dict[object, object], value).items())[:10]}
    return value


def _trusted_signer_status(flattened: dict[str, object]) -> str:
    for key in ("trusted_signer_status", "trust.status", "trust_status", "signer_trust", "certificate.trust_status"):
        value = flattened.get(key)
        if value is None:
            continue
        normalized = str(value).strip().lower()
        if normalized in {"trusted", "valid", "ok", "verified"}:
            return "trusted"
        if normalized in {"untrusted", "invalid", "revoked", "expired", "unknown"}:
            return normalized
    if _truthy(flattened.get("trusted")) or _truthy(flattened.get("trust.trusted")):
        return "trusted"
    return "unknown"


def _first_string(flattened: dict[str, object], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = flattened.get(key)
        if value not in {None, ""}:
            return str(value)
    return ""


def _truthy(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y"}
