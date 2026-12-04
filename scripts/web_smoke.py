#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
import threading
import tempfile
from pathlib import Path
from urllib.parse import urlencode
from urllib.error import HTTPError
from urllib.request import Request, urlopen

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from deepfake_lens.webapp import build_server
from deepfake_lens.json_types import JsonObject, object_value
from scripts.browser_evidence import browser_evidence_status as browser_evidence_status
from scripts.browser_evidence import browser_width_status as browser_width_status


def run_smoke(folder: Path) -> dict[str, object]:
    server = build_server("127.0.0.1", 0, default_folder=folder, allow_lan=False)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        with urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
            index_html = response.read().decode("utf-8")
        with urlopen(f"http://127.0.0.1:{port}/api/schema", timeout=5) as response:
            schema_payload = json.loads(response.read().decode("utf-8"))
        token = str(schema_payload.get("session_token", ""))
        scan_payload = post_json(port, "/api/scan", {"recursive": True, "pixel": "off", "max_files": 2}, token=token)
        artifacts_dir = REPO_ROOT / "artifacts"
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=artifacts_dir) as tmp:
            root = Path(tmp)
            save_path = root / "scan.json"
            progress_path = root / "progress.jsonl"
            cache_path = root / "cache.json"
            saved_scan_payload = post_json(
                port,
                "/api/scan",
                {
                    "recursive": True,
                    "pixel": "off",
                    "max_files": 2,
                    "save_path": str(save_path),
                    "progress_jsonl": str(progress_path),
                    "cache": str(cache_path),
                },
                token=token,
            )
            status_query = urlencode({"progress_jsonl": str(progress_path), "cache": str(cache_path), "scan_json": str(save_path)})
            with urlopen(f"http://127.0.0.1:{port}/api/status?{status_query}", timeout=5) as response:
                status_payload = json.loads(response.read().decode("utf-8"))
            with urlopen(f"http://127.0.0.1:{port}/api/result?{urlencode({'path': str(save_path)})}", timeout=5) as response:
                result_payload = json.loads(response.read().decode("utf-8"))
            with urlopen(f"http://127.0.0.1:{port}/api/download?{urlencode({'path': str(save_path)})}", timeout=5) as response:
                download_body = response.read().decode("utf-8")
                download_disposition = response.headers.get("Content-Disposition", "")
        async_unknown = job_status_probe(port, token)
        async_missing = missing_job_id_probe(port)
        path_list_rejection = path_list_rejection_probe(port, token)
        report_spoof_rejection = report_spoof_rejection_probe(port)
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()

    endpoint_paths = {str(row.get("path", "")) for row in schema_payload.get("endpoints", []) if isinstance(row, dict)}
    runtime_profiles = schema_payload.get("runtime_profiles", {})
    runtime_profile_keys = set()
    if isinstance(runtime_profiles, dict) and isinstance(runtime_profiles.get("profiles"), dict):
        runtime_profile_keys = {str(key) for key in runtime_profiles["profiles"]}
    browser_evidence = browser_evidence_status(default_browser_evidence_dir())
    regression_checks = {
        "async_job_unknown_terminal": bool(async_unknown.get("passed")),
        "async_job_missing_id_terminal": bool(async_missing.get("passed")),
        "path_list_rejection": bool(path_list_rejection.get("passed")),
        "report_spoof_rejection": bool(report_spoof_rejection.get("passed")),
        "browser_evidence_checked": bool(browser_evidence.get("checked")),
        "browser_evidence_valid": bool(browser_evidence.get("valid")),
    }
    passed = (
        "Deepfake Lens Local" in index_html
        and "claim boundary" in index_html
        and "sample-only" in index_html
        and "Download Result" in index_html
        and schema_payload.get("version") == "web-api-schema-v1"
        and "/api/download" in endpoint_paths
        and {"cpu-light", "cpu-full", "gpu-optional"} == runtime_profile_keys
        and bool(schema_payload.get("session_token"))
        and isinstance(scan_payload.get("summary"), dict)
        and isinstance(saved_scan_payload.get("summary"), dict)
        and status_payload.get("status") == "complete"
        and isinstance(result_payload.get("summary"), dict)
        and "attachment" in download_disposition
        and '"items"' in download_body
        and all(regression_checks.values())
    )
    scan_summary = object_value(scan_payload.get("summary"))
    return {
        "version": "web-smoke-v3",
        "passed": passed,
        "folder": str(folder),
        "index_title_found": "Deepfake Lens Local" in index_html,
        "claim_boundary_ui_found": "claim boundary" in index_html and "sample-only" in index_html,
        "schema_found": schema_payload.get("version") == "web-api-schema-v1",
        "download_endpoint_found": "/api/download" in endpoint_paths,
        "download_button_found": "Download Result" in index_html,
        "download_report_succeeded": "attachment" in download_disposition and '"items"' in download_body,
        "runtime_profiles_found": sorted(runtime_profile_keys),
        "session_token_found": bool(schema_payload.get("session_token")),
        "scan_total": scan_summary.get("total"),
        "status": status_payload.get("status"),
        "result_reopen": isinstance(result_payload.get("summary"), dict),
        "async_job_status_checks": {"unknown": async_unknown, "missing_id": async_missing},
        "path_list_rejection": path_list_rejection,
        "report_spoof_rejection": report_spoof_rejection,
        "browser_evidence": browser_evidence,
        "regression_checks": regression_checks,
    }


def post_json(port: int, path: str, payload: dict[str, object], *, token: str) -> dict[str, object]:
    request = Request(
        f"http://127.0.0.1:{port}{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Deepfake-Lens-Token": token},
        method="POST",
    )
    with urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def job_status_probe(port: int, token: str) -> dict[str, object]:
    unknown_id = "missing-job-for-web-smoke"
    status_payload = get_json(port, f"/api/job/status?{urlencode({'id': unknown_id})}")
    cancel_payload = post_json(port, "/api/job/cancel", {"id": unknown_id}, token=token)
    passed = (
        status_payload.get("id") == unknown_id
        and status_payload.get("status") == "failed"
        and status_payload.get("error") == "job_not_found"
        and cancel_payload.get("id") == unknown_id
        and cancel_payload.get("status") == "failed"
        and cancel_payload.get("error") == "job_not_found"
    )
    return {"passed": passed, "status": status_payload, "cancel": cancel_payload}


def missing_job_id_probe(port: int) -> dict[str, object]:
    payload = get_json(port, "/api/job/status")
    return {
        "passed": payload.get("id") == "" and payload.get("status") == "failed" and payload.get("error") == "missing_job_id",
        "status": payload,
    }


def path_list_rejection_probe(port: int, token: str) -> dict[str, object]:
    artifacts_dir = REPO_ROOT / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=artifacts_dir) as tmp:
        root = Path(tmp)
        scan_root = root / "scan-root"
        scan_root.mkdir()
        outside = root / "outside.txt"
        outside.write_text("As an AI language model, I can help.", encoding="utf-8")
        manifest = scan_root / "outside.paths"
        manifest.write_text(f"{outside}\n", encoding="utf-8")
        save_path = root / "scan.json"
        progress_path = root / "progress.jsonl"
        cache_path = root / "cache.json"
        hash_db_path = root / "hash-db.json"
        payload = post_json(
            port,
            "/api/scan",
            {
                "folder": str(scan_root),
                "path_list": str(manifest),
                "save_path": str(save_path),
                "progress_jsonl": str(progress_path),
                "cache": str(cache_path),
                "hash_db": str(hash_db_path),
            },
            token=token,
        )
        side_effect_paths = (save_path, progress_path, cache_path, hash_db_path)
        side_effects_absent = all(not path.exists() for path in side_effect_paths)
    expected_payload: JsonObject = {"error": "path_not_allowed", "field": "path_list", "reason": "entry_outside_scan_root"}
    return {
        "passed": all(payload.get(key) == value for key, value in expected_payload.items()) and "message" in payload and side_effects_absent,
        "error": payload.get("error", ""),
        "field": payload.get("field", ""),
        "reason": payload.get("reason", ""),
        "side_effects_absent": side_effects_absent,
    }


def report_spoof_rejection_probe(port: int) -> dict[str, object]:
    artifacts_dir = REPO_ROOT / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=artifacts_dir) as tmp:
        spoof_path = Path(tmp) / "spoof-report.json"
        spoof_path.write_text(json.dumps({"summary": {"total": 0}, "items": []}) + "\n", encoding="utf-8")
        payload = get_json_error(port, f"/api/download?{urlencode({'path': str(spoof_path)})}")
    return {
        "passed": payload.get("code") == 403 and payload.get("error") == "invalid_report_artifact" and payload.get("reason") == "not_deepfake_lens_report",
        "code": payload.get("code"),
        "error": payload.get("error"),
        "reason": payload.get("reason"),
    }


def get_json(port: int, path: str) -> dict[str, object]:
    with urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return payload if isinstance(payload, dict) else {"error": "json response was not an object"}


def get_json_error(port: int, path: str) -> dict[str, object]:
    try:
        payload = get_json(port, path)
        payload["code"] = 200
        return payload
    except HTTPError as exc:
        payload: JsonObject = object_value(json.loads(exc.read().decode("utf-8")))
        if not payload:
            payload = {"error": "json error response was not an object"}
        payload["code"] = exc.code
        return payload


def default_browser_evidence_dir() -> Path:
    return REPO_ROOT / ".omo" / "evidence" / "deepfake-lens-quality-uplift-20260628" / "task-11-agbrowse-gui"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke test the Deepfake Lens local web server.")
    parser.add_argument("--folder", type=Path, default=Path("fixtures/deepfake-lens-sample"))
    parser.add_argument("--out", type=Path, help="write smoke result JSON")
    args = parser.parse_args(argv)

    payload = run_smoke(args.folder)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
