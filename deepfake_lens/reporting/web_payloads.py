from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Final
from urllib.parse import parse_qs

from ..case_report import CASE_REPORT_VERSION
from ..case_report_contract import CASE_REPORT_SCHEMA_VERSION
from ..claim_policy.status_contract import has_forbidden_public_claim
from ..core_scan import SCAN_REPORT_VERSION
from ..json_types import object_value
from ..large_scan import build_scan_status, merge_scan_reports, write_merged_scan_report
from ..operator_workflow import build_web_api_schema
from ..report_consistency_w10 import CONSISTENCY_VERSION, attach_claim_consistency, build_support_claim_consistency
from ..temporal import build_temporal_consistency_report, write_temporal_consistency_report
from ..web.security import MUTATING_ENDPOINTS
from ..web.errors import WebErrorPayload, WebPayload, web_error
from ..webapp_params import _download_content_type, _download_name, _int_param, _is_within, _multi_values, _optional_path

MAX_WEB_REPORT_BYTES = 50 * 1024 * 1024
MAX_MERGE_REPORT_COUNT: Final = 32
MAX_MERGE_REPORT_BYTES: Final = 50 * 1024 * 1024
MAX_MERGE_AGGREGATE_BYTES: Final = 200 * 1024 * 1024
MERGE_REPORT_VERSION: Final = "scan-merge-v1"
NEUTRALIZED_IMPORT_TEXT: Final = "removed by local claim policy"
SCAN_STATUS_VERSION: Final = "scan-status-v1"
TEMPORAL_REPORT_VERSION: Final = "temporal-consistency-report-v1"
UNSAFE_CONFIRMATION_PATTERN: Final = re.compile(r"\bconfirmed\s+(?:fake|authentic)\b", re.IGNORECASE)
UNSUPPORTED_DOWNLOAD_CLAIM_LEVELS: Final = frozenset({"L4", "L4.5", "L5"})
CLAIM_LEVEL_KEYS: Final = frozenset({"claim_level", "claim_ceiling", "strength_level", "best_claim"})
UNTRUSTED_CLAIM_SURFACE_KEYS: Final = frozenset(
    {
        "claim_boundary",
        "claim_honesty",
        "claim_strength",
        "claim_level",
        "claim_ceiling",
        "claim_strength_level",
        "strength_level",
        "best_claim",
    }
)

def _schema_payload(*, session_token: str = "") -> WebPayload:
    payload = build_web_api_schema()
    payload["session_token"] = session_token
    payload["csrf_header"] = "X-Deepfake-Lens-Token"
    payload["mutating_method"] = "POST"
    payload["mutating_endpoints"] = sorted(MUTATING_ENDPOINTS)
    return payload

def _result_payload(query: str) -> WebPayload:
    params = parse_qs(query)
    result_path = _optional_path(params.get("path", [""])[0])
    if result_path is None:
        return web_error("missing_result_path", "Result reopen requires a local result path.", {"field": "path"})
    try:
        if result_path.stat().st_size > MAX_WEB_REPORT_BYTES:
            return web_error("result_too_large", "Result file is too large for local web reopen.", {"field": "path"})
        raw_payload: object = json.loads(result_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return web_error("invalid_result_artifact", "Result file could not be opened as local JSON.", {"field": "path", "path": str(result_path)})
    if not isinstance(raw_payload, dict):
        return web_error("invalid_result_artifact", "Result JSON must be an object.", {"field": "path", "path": str(result_path)})
    payload = object_value(raw_payload)
    payload["loaded_from"] = str(result_path)
    is_claim_artifact = _is_result_claim_artifact(payload) or _looks_like_imported_claim_artifact(payload)
    if is_claim_artifact:
        payload.pop("claim_consistency", None)
        if isinstance(payload.get("scan_json"), dict):
            payload["claim_consistency"] = build_support_claim_consistency(payload)
        else:
            attach_claim_consistency(payload)
        _strip_untrusted_claim_surfaces(payload)
        _cap_untrusted_import(payload)
    else:
        payload.pop("claim_consistency", None)
        _strip_untrusted_claim_surfaces(payload)
        payload["artifact_validation"] = {
            "status": "unrecognized",
            "message": "result reopen treats this as local JSON, not a validated Deepfake Lens artifact",
        }
    return payload


def _strip_untrusted_claim_surfaces(value: object) -> None:
    if isinstance(value, dict):
        for key in tuple(value):
            if key in UNTRUSTED_CLAIM_SURFACE_KEYS or _is_unsafe_claim_text(str(key)):
                value.pop(key, None)
            elif isinstance(value[key], str) and _is_unsafe_claim_text(value[key]):
                value[key] = NEUTRALIZED_IMPORT_TEXT
            else:
                _strip_untrusted_claim_surfaces(value[key])
    elif isinstance(value, list):
        for index, item in enumerate(value):
            if isinstance(item, str) and _is_unsafe_claim_text(item):
                value[index] = NEUTRALIZED_IMPORT_TEXT
            else:
                _strip_untrusted_claim_surfaces(item)


def _is_unsafe_claim_text(value: str) -> bool:
    return has_forbidden_public_claim(value) or UNSAFE_CONFIRMATION_PATTERN.search(value) is not None

def _download_payload(query: str) -> tuple[int, bytes, str, str, WebErrorPayload | None]:
    params = parse_qs(query)
    report_path = _optional_path(params.get("path", [""])[0])
    if report_path is None:
        return (400, b"", "error.json", "application/json; charset=utf-8", web_error("missing_report_path", "Download requires a local report path.", {"field": "path"}))
    try:
        if report_path.stat().st_size > MAX_WEB_REPORT_BYTES:
            return (
                413,
                b"",
                "error.json",
                "application/json; charset=utf-8",
                web_error("report_too_large", "Report file is too large for local web download.", {"field": "path"}),
            )
        validation_error = _download_report_error(report_path)
        if validation_error:
            return (403, b"", "error.json", "application/json; charset=utf-8", validation_error)
        return (200, report_path.read_bytes(), _download_name(report_path), _download_content_type(report_path), None)
    except OSError:
        return (
            404,
            b"",
            "error.json",
            "application/json; charset=utf-8",
            web_error("report_not_found", "Report path could not be opened for local download.", {"field": "path"}),
        )
    except json.JSONDecodeError:
        return (
            403,
            b"",
            "error.json",
            "application/json; charset=utf-8",
            web_error("invalid_report_artifact", "Download requires a JSON Deepfake Lens report artifact.", {"field": "path", "reason": "malformed_json"}),
        )


def _download_report_error(path: Path) -> WebErrorPayload | None:
    if path.suffix.lower() != ".json":
        return web_error("unsupported_report_path", "Download requires a JSON report artifact.", {"field": "path", "reason": "unsupported_extension"})
    raw_payload: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw_payload, dict):
        return web_error("invalid_report_artifact", "Download report JSON must be an object.", {"field": "path", "reason": "non_object_json"})
    payload = object_value(raw_payload)
    if not _is_download_report_payload(payload):
        return web_error("invalid_report_artifact", "Download requires a Deepfake Lens report artifact.", {"field": "path", "reason": "not_deepfake_lens_report"})
    if _has_unsafe_download_claim(payload):
        return web_error(
            "invalid_report_artifact",
            "Download rejected report content that exceeds the local pilot claim boundary.",
            {"field": "path", "reason": "unsafe_claim_content"},
        )
    return None


def _has_unsafe_download_claim(payload: dict[str, object]) -> bool:
    text = json.dumps(payload, ensure_ascii=False)
    return _is_unsafe_claim_text(text) or _contains_unsupported_claim_level(payload)


def _contains_unsupported_claim_level(value: object, *, key: str = "") -> bool:
    if key in CLAIM_LEVEL_KEYS and isinstance(value, str):
        return value.upper() in UNSUPPORTED_DOWNLOAD_CLAIM_LEVELS
    if isinstance(value, dict):
        return any(_contains_unsupported_claim_level(item, key=str(name)) for name, item in value.items())
    if isinstance(value, list):
        return any(_contains_unsupported_claim_level(item) for item in value)
    return False


def _is_download_report_payload(payload: dict[str, object]) -> bool:
    return (
        _is_scan_report_payload(payload)
        or _is_merge_report_payload(payload)
        or _is_temporal_report_payload(payload)
        or _is_scan_status_payload(payload)
    )


def _is_result_claim_artifact(payload: dict[str, object]) -> bool:
    return _is_download_report_payload(payload) or _is_case_report_payload(payload) or _is_scan_evidence_package(payload)


def _is_scan_report_payload(payload: dict[str, object]) -> bool:
    return (
        payload.get("version") == SCAN_REPORT_VERSION
        and isinstance(payload.get("summary"), dict)
        and isinstance(payload.get("items"), list)
    )


def _is_merge_report_payload(payload: dict[str, object]) -> bool:
    merge = payload.get("merge")
    return (
        isinstance(merge, dict)
        and merge.get("version") == MERGE_REPORT_VERSION
        and isinstance(payload.get("summary"), dict)
        and isinstance(payload.get("items"), list)
    )


def _is_temporal_report_payload(payload: dict[str, object]) -> bool:
    return payload.get("version") == TEMPORAL_REPORT_VERSION and isinstance(payload.get("groups"), list)


def _is_scan_status_payload(payload: dict[str, object]) -> bool:
    return payload.get("version") == SCAN_STATUS_VERSION and isinstance(payload.get("status"), str)


def _is_case_report_payload(payload: dict[str, object]) -> bool:
    schema = payload.get("schema")
    boundary = payload.get("claim_boundary")
    target = payload.get("target")
    rows = payload.get("file_evidence")
    return (
        payload.get("version") == CASE_REPORT_VERSION
        and isinstance(schema, dict)
        and schema.get("version") == CASE_REPORT_SCHEMA_VERSION
        and isinstance(boundary, dict)
        and boundary.get("version") == "deepfake-lens-claim-boundary-v1"
        and isinstance(target, dict)
        and _is_sha256(target.get("sha256"))
        and isinstance(rows, list)
        and all(isinstance(row, dict) and _is_sha256(row.get("sha256")) for row in rows)
    )


def _is_scan_evidence_package(payload: dict[str, object]) -> bool:
    scan_json = payload.get("scan_json")
    return (
        payload.get("version") == "deepfake-lens-scan-evidence-report-v1"
        and isinstance(scan_json, dict)
        and _is_sha256(scan_json.get("sha256"))
        and isinstance(scan_json.get("size_bytes"), int)
        and isinstance(payload.get("summary"), dict)
    )


def _looks_like_imported_claim_artifact(payload: dict[str, object]) -> bool:
    return (
        _is_case_report_payload(payload)
        or _is_scan_evidence_package(payload)
        or (isinstance(payload.get("claim_boundary"), dict) and isinstance(payload.get("file_evidence"), list))
        or isinstance(payload.get("scan_json"), dict)
    )


def _cap_untrusted_import(payload: dict[str, object]) -> None:
    limitation = "Imported JSON is an unverified support artifact and cannot exceed L1 without independent integrity review."
    boundary = object_value(payload.get("claim_boundary"))
    boundary["version"] = "deepfake-lens-claim-boundary-v1"
    boundary["claim_strength_level"] = "L1"
    boundary["why_not_stronger"] = [limitation]
    boundary["unsupported_lanes"] = ["external_integrity", "chain_of_custody"]
    payload["claim_boundary"] = boundary
    payload["claim_strength"] = {"level": "L1", "blockers": [limitation]}
    payload["claim_level"] = "L1"
    consistency = object_value(payload.get("claim_consistency"))
    consistency["version"] = CONSISTENCY_VERSION
    consistency["claim_level"] = "L1"
    consistency["claim_label"] = "untrusted support artifact"
    consistency["verdict_label"] = "support_only"
    consistency["confidence"] = "not_applicable"
    consistency["claim_source"] = "unverified_import"
    existing_limitations = consistency.get("why_not_stronger")
    why_not_stronger = [
        value
        for value in existing_limitations
        if isinstance(value, str)
    ] if isinstance(existing_limitations, list) else []
    consistency["why_not_stronger"] = list(dict.fromkeys([*why_not_stronger, limitation]))
    consistency["strong_claim_gates"] = []
    payload["claim_consistency"] = consistency
    payload["artifact_validation"] = {
        "status": "untrusted_support",
        "claim_ceiling": "L1",
        "message": limitation,
        "strict_schema_match": _is_case_report_payload(payload) or _is_scan_evidence_package(payload),
    }


def _is_sha256(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(character in "0123456789abcdefABCDEF" for character in value)

def _status_payload(query: str) -> WebPayload:
    params = parse_qs(query)
    try:
        return build_scan_status(
            progress_path=_optional_path(params.get("progress_jsonl", [""])[0]),
            cache_path=_optional_path(params.get("cache", [""])[0]),
            scan_json_path=_optional_path(params.get("scan_json", [""])[0] or params.get("path", [""])[0]),
        )
    except (OSError, ValueError):
        return web_error("scan_status_failed", "Scan status could not read the requested local artifacts.")

def _merge_payload(query: str) -> WebPayload:
    params = parse_qs(query)
    maybe_report_paths = [_optional_path(value) for value in _multi_values(params, "report") + _multi_values(params, "reports")]
    report_paths: list[Path | str] = [path for path in maybe_report_paths if path is not None]
    if not report_paths:
        return web_error("missing_report_path", "Merge requires at least one local report path.", {"field": "report"})
    if len(report_paths) > MAX_MERGE_REPORT_COUNT:
        return web_error(
            "report_merge_limit_exceeded",
            "Merge includes too many local report paths.",
            {"field": "report", "reason": "report_count_exceeded", "detail": f"maximum={MAX_MERGE_REPORT_COUNT}"},
        )
    out_path = _optional_path(params.get("out", [""])[0])
    try:
        aggregate_bytes = 0
        for report_path in report_paths:
            report_bytes = Path(report_path).stat().st_size
            if report_bytes > MAX_MERGE_REPORT_BYTES:
                return web_error(
                    "report_merge_report_too_large",
                    "A merge report exceeds the per-report size ceiling.",
                    {"field": "report", "path": str(report_path), "reason": "per_report_bytes_exceeded", "detail": f"maximum_bytes={MAX_MERGE_REPORT_BYTES}"},
                )
            aggregate_bytes += report_bytes
            if aggregate_bytes > MAX_MERGE_AGGREGATE_BYTES:
                return web_error(
                    "report_merge_aggregate_too_large",
                    "Merge reports exceed the aggregate size ceiling.",
                    {"field": "report", "reason": "aggregate_bytes_exceeded", "detail": f"maximum_bytes={MAX_MERGE_AGGREGATE_BYTES}"},
                )
        payload = write_merged_scan_report(out_path, report_paths) if out_path else merge_scan_reports(report_paths)
        if out_path:
            payload["saved_to"] = str(out_path)
        return payload
    except (OSError, ValueError, json.JSONDecodeError):
        return web_error("report_merge_failed", "Reports could not be merged from the requested local artifacts.")

def _temporal_payload(query: str) -> WebPayload:
    params = parse_qs(query)
    result_path = _optional_path(params.get("path", [""])[0] or params.get("scan_json", [""])[0])
    if result_path is None:
        return web_error("missing_result_path", "Temporal analysis requires a local result path.", {"field": "path"})
    out_path = _optional_path(params.get("out", [""])[0])
    threshold = _int_param(params, "threshold", 67, min_value=1)
    try:
        if result_path.stat().st_size > 50 * 1024 * 1024:
            return web_error("result_too_large", "Result file is too large for temporal web analysis.", {"field": "path"})
        raw_scan_payload: object = json.loads(result_path.read_text(encoding="utf-8"))
        if not isinstance(raw_scan_payload, dict):
            return web_error("invalid_result_artifact", "Result JSON must be an object.", {"field": "path", "path": str(result_path)})
        scan_payload = object_value(raw_scan_payload)
        payload = (
            write_temporal_consistency_report(out_path, scan_payload, threshold=threshold)
            if out_path
            else build_temporal_consistency_report(scan_payload, threshold=threshold)
        )
        payload["loaded_from"] = str(result_path)
        if out_path:
            payload["saved_to"] = str(out_path)
        return payload
    except (OSError, ValueError, json.JSONDecodeError):
        return web_error("temporal_analysis_failed", "Temporal analysis could not read the requested local result.", {"field": "path", "path": str(result_path)})

def _heatmap_payload(query: str) -> tuple[int, bytes, str]:
    params = parse_qs(query)
    path_value = params.get("path", [""])[0]
    root_value = params.get("root", [""])[0]
    if not path_value or not root_value:
        return 400, b"missing path or root", "missing"
    path = Path(path_value).expanduser().resolve()
    root = Path(root_value).expanduser().resolve()
    if path.suffix.lower() != ".png" or not _is_within(path, root):
        return 403, b"forbidden", "forbidden"
    try:
        data = path.read_bytes()
    except OSError:
        return 404, b"not found", "not-found"
    return 200, data, ""
