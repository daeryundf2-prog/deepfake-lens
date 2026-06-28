from __future__ import annotations

import hashlib
import json
from typing import cast


def parse_verifier_payload(stdout: str) -> object:
    text = stdout.strip()
    if not text:
        return {}
    try:
        payload = cast(object, json.loads(text))
        return payload
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if 0 <= start < end:
            try:
                payload = cast(object, json.loads(text[start : end + 1]))
                return payload
            except json.JSONDecodeError:
                return {"text": text[:1200]}
    return {"text": text[:1200]}


def classify_verifier_result(payload: object, stdout: str, stderr: str, returncode: int, *, kind: str) -> str:
    flattened = flatten_json(payload)
    text = " ".join([json.dumps(flattened, ensure_ascii=False), stdout, stderr]).lower()
    if kind == "provider_watermark":
        return _classify_watermark(flattened, text, returncode)
    return _classify_c2pa(payload, flattened, text, returncode)


def verifier_payload_parse_error(payload: object, stdout: str) -> bool:
    text = stdout.strip()
    flattened = flatten_json(payload)
    return text.startswith(("{", "[")) and "text" in flattened


def verifier_scope_fields(payload: object, *, kind: str) -> dict[str, object]:
    flattened = flatten_json(payload)
    provider_scope = "provider_watermark" if kind == "provider_watermark" else "c2pa_content_credentials"
    if kind == "provider_watermark":
        provider = _first_string(flattened, ("provider", "watermark_provider", "detector", "tool", "verifier"))
        model = _first_string(flattened, ("model", "generator_model", "tool_or_model", "claim_generator"))
        return {
            "provider_scope": _watermark_provider_scope(provider),
            "trusted_signer_status": "not_applicable",
            "signer": "",
            "tool_or_model": model or provider,
            "digital_source_type": "",
            "absence_limitation": "watermark_absence_is_not_human_origin_proof",
        }
    return {
        "provider_scope": provider_scope,
        "trusted_signer_status": _trusted_signer_status(flattened),
        "signer": _first_string(flattened, ("signer", "issuer", "certificate.subject", "certificate_issuer", "claim_signer")),
        "tool_or_model": _first_string(flattened, ("claim_generator", "generator", "model", "tool", "software_agent")),
        "digital_source_type": _first_string(flattened, ("digital_source_type", "digitalSourceType", "source_type", "claim.source_type")),
        "absence_limitation": "c2pa_absence_is_not_human_origin_proof",
    }


def sidecar_has_verifier_audit_hash(flattened: dict[str, object]) -> bool:
    return any(_looks_like_sha256(flattened.get(key)) for key in ("raw_output_sha256", "stdout_sha256", "stderr_sha256", "command_sha256", "payload_sha256"))


def hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()


def hash_json(value: object) -> str:
    return hash_text(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str))


def flatten_json(payload: object, *, prefix: str = "", limit: int = 80) -> dict[str, object]:
    flattened: dict[str, object] = {}
    if isinstance(payload, dict):
        for key, value in _dict_items(cast(dict[object, object], payload)):
            if len(flattened) >= limit:
                break
            name = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(value, dict):
                flattened.update(flatten_json(cast(dict[object, object], value), prefix=name, limit=limit - len(flattened)))
            elif isinstance(value, list):
                flattened.update(flatten_json(cast(list[object], value), prefix=name, limit=limit - len(flattened)))
            else:
                flattened[name] = value
    elif isinstance(payload, list):
        for index, value in enumerate(_list_items(cast(list[object], payload), limit=limit)):
            flattened.update(flatten_json(value, prefix=f"{prefix}.{index}" if prefix else str(index), limit=limit - len(flattened)))
    else:
        flattened[prefix or "value"] = payload
    return flattened


def _dict_items(payload: dict[object, object]) -> list[tuple[str, object]]:
    return [(str(key), value) for key, value in payload.items()]


def _list_items(payload: list[object], *, limit: int) -> list[object]:
    return list(payload[:limit])


def _classify_watermark(flattened: dict[str, object], text: str, returncode: int) -> str:
    status = str(flattened.get("status") or flattened.get("result") or "").lower()
    if status in {"tampered", "invalid", "stripped"}:
        return "tampered"
    if _truthy(flattened.get("verified")) or _truthy(flattened.get("detected")) or _truthy(flattened.get("synthid_detected")) or _truthy(flattened.get("watermark_detected")):
        return "verified"
    if status in {"not_detected", "missing", "absent", "negative"}:
        return "missing"
    if returncode != 0:
        return "error"
    return "present_unverified" if text.strip() else "missing"


def _classify_c2pa(payload: object, flattened: dict[str, object], text: str, returncode: int) -> str:
    validation = _raw_validation_status(payload, flattened)
    if _validation_has_errors(validation):
        return "tampered"
    if returncode != 0:
        if _contains_any(text, ("no claim", "no manifest", "not found", "could not find", "not a c2pa")):
            return "missing"
        if _contains_any(text, ("validation", "invalid", "tamper", "trust", "signature")):
            return "tampered"
        return "error"
    if _contains_any(text, ("tamper", "invalid signature")):
        return "tampered"
    if text.strip():
        return "verified"
    return "missing"


def _raw_validation_status(payload: object, flattened: dict[str, object]) -> object:
    if isinstance(payload, dict):
        typed_payload = cast(dict[object, object], payload)
        for key in ("validation_status", "validationStatus", "validation"):
            if key in typed_payload:
                return typed_payload[key]
    return flattened.get("validation_status")


def _validation_has_errors(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, list):
        return len(cast(list[object], value)) > 0
    if isinstance(value, dict):
        return bool(cast(dict[object, object], value))
    normalized = str(value).strip().lower()
    return normalized not in {"", "[]", "ok", "valid", "none"}


def _truthy(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y", "tampered", "invalid", "stripped"}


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


def _watermark_provider_scope(provider: str) -> str:
    normalized = provider.lower()
    if "synth" in normalized or "google" in normalized:
        return "synthid_google_or_partner_watermark"
    return "provider_watermark"


def _looks_like_sha256(value: object) -> bool:
    if not isinstance(value, str) or len(value) != 64:
        return False
    return all(char in "0123456789abcdefABCDEF" for char in value)


def _contains_any(value: str, markers: tuple[str, ...] | set[str]) -> bool:
    return any(marker in value for marker in markers)
