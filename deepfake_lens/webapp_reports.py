from __future__ import annotations

import json
from pathlib import Path
from typing import Final
from urllib.parse import parse_qs

from .core_scan import SCAN_REPORT_VERSION
from .large_scan import build_scan_status, merge_scan_reports, write_merged_scan_report
from .operator_workflow import build_web_api_schema
from .report_consistency_w10 import attach_claim_consistency
from .temporal import build_temporal_consistency_report, write_temporal_consistency_report
from .web_security import MUTATING_ENDPOINTS
from .webapp_params import _download_content_type, _download_name, _int_param, _is_within, _multi_values, _optional_path

MAX_WEB_REPORT_BYTES = 50 * 1024 * 1024
MERGE_REPORT_VERSION: Final = "scan-merge-v1"
SCAN_STATUS_VERSION: Final = "scan-status-v1"
TEMPORAL_REPORT_VERSION: Final = "temporal-consistency-report-v1"

def _schema_payload(*, session_token: str = "") -> dict[str, object]:
    payload = build_web_api_schema()
    payload["session_token"] = session_token
    payload["csrf_header"] = "X-Deepfake-Lens-Token"
    payload["mutating_method"] = "POST"
    payload["mutating_endpoints"] = sorted(MUTATING_ENDPOINTS)
    return payload

def _result_payload(query: str) -> dict[str, object]:
    params = parse_qs(query)
    result_path = _optional_path(params.get("path", [""])[0])
    if result_path is None:
        return {"error": "missing result path"}
    try:
        if result_path.stat().st_size > MAX_WEB_REPORT_BYTES:
            return {"error": "result file is too large for web reopen"}
        payload = json.loads(result_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"error": str(exc), "path": str(result_path)}
    if not isinstance(payload, dict):
        return {"error": "result JSON must be an object", "path": str(result_path)}
    payload["loaded_from"] = str(result_path)
    if _is_result_claim_artifact(payload):
        attach_claim_consistency(payload)
    else:
        payload.pop("claim_consistency", None)
        payload["artifact_validation"] = {
            "status": "unrecognized",
            "message": "result reopen treats this as local JSON, not a validated Deepfake Lens artifact",
        }
    return payload

def _download_payload(query: str) -> tuple[int, bytes, str, str, str]:
    params = parse_qs(query)
    report_path = _optional_path(params.get("path", [""])[0])
    if report_path is None:
        return (400, b"", "error.json", "application/json; charset=utf-8", "missing report path")
    try:
        if report_path.stat().st_size > MAX_WEB_REPORT_BYTES:
            return (413, b"", "error.json", "application/json; charset=utf-8", "report file is too large for web download")
        validation_error = _download_report_error(report_path)
        if validation_error:
            return (403, b"", "error.json", "application/json; charset=utf-8", validation_error)
        return (200, report_path.read_bytes(), _download_name(report_path), _download_content_type(report_path), "")
    except OSError as exc:
        return (404, b"", "error.json", "application/json; charset=utf-8", str(exc))
    except json.JSONDecodeError as exc:
        return (403, b"", "error.json", "application/json; charset=utf-8", f"download requires JSON report artifact: {exc.msg}")


def _download_report_error(path: Path) -> str:
    if path.suffix.lower() != ".json":
        return "download requires JSON report artifact"
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        return "download JSON report must be an object"
    if not _is_download_report_payload(payload):
        return "download requires Deepfake Lens report artifact"
    return ""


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
    return isinstance(payload.get("claim_boundary"), dict) and isinstance(payload.get("file_evidence"), list)


def _is_scan_evidence_package(payload: dict[str, object]) -> bool:
    scan_json = payload.get("scan_json")
    return isinstance(scan_json, dict) and isinstance(scan_json.get("sha256"), str)

def _status_payload(query: str) -> dict[str, object]:
    params = parse_qs(query)
    try:
        return build_scan_status(
            progress_path=_optional_path(params.get("progress_jsonl", [""])[0]),
            cache_path=_optional_path(params.get("cache", [""])[0]),
            scan_json_path=_optional_path(params.get("scan_json", [""])[0] or params.get("path", [""])[0]),
        )
    except (OSError, ValueError) as exc:
        return {"error": str(exc)}

def _merge_payload(query: str) -> dict[str, object]:
    params = parse_qs(query)
    maybe_report_paths = [_optional_path(value) for value in _multi_values(params, "report") + _multi_values(params, "reports")]
    report_paths: list[Path | str] = [path for path in maybe_report_paths if path is not None]
    if not report_paths:
        return {"error": "missing report"}
    out_path = _optional_path(params.get("out", [""])[0])
    try:
        payload = write_merged_scan_report(out_path, report_paths) if out_path else merge_scan_reports(report_paths)
        if out_path:
            payload["saved_to"] = str(out_path)
        return payload
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {"error": str(exc)}

def _temporal_payload(query: str) -> dict[str, object]:
    params = parse_qs(query)
    result_path = _optional_path(params.get("path", [""])[0] or params.get("scan_json", [""])[0])
    if result_path is None:
        return {"error": "missing result path"}
    out_path = _optional_path(params.get("out", [""])[0])
    threshold = _int_param(params, "threshold", 67, min_value=1)
    try:
        if result_path.stat().st_size > 50 * 1024 * 1024:
            return {"error": "result file is too large for temporal web analysis"}
        scan_payload = json.loads(result_path.read_text(encoding="utf-8"))
        if not isinstance(scan_payload, dict):
            return {"error": "result JSON must be an object", "path": str(result_path)}
        payload = (
            write_temporal_consistency_report(out_path, scan_payload, threshold=threshold)
            if out_path
            else build_temporal_consistency_report(scan_payload, threshold=threshold)
        )
        payload["loaded_from"] = str(result_path)
        if out_path:
            payload["saved_to"] = str(out_path)
        return payload
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {"error": str(exc), "path": str(result_path)}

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
