from __future__ import annotations

import json
from pathlib import Path

from .runtime_profiles import build_runtime_profiles


CLI_EXIT_CODES: dict[str, int] = {
    "success": 0,
    "internal_error": 1,
    "unsupported_input": 2,
    "missing_dependency": 3,
    "invalid_manifest": 4,
}


class InvalidManifestError(ValueError):
    def __init__(self, path: Path | str, line_number: int, detail: str) -> None:
        self.path: Path = Path(path)
        self.line_number: int = line_number
        self.detail: str = detail
        super().__init__(f"invalid_manifest: {self.path}:{line_number}: {detail}")


def load_path_list_manifest(path: Path | str) -> list[Path]:
    manifest_path = Path(path)
    paths: list[Path] = []
    for line_number, line in enumerate(manifest_path.read_text(encoding="utf-8").splitlines(), 1):
        value = line.strip()
        if not value:
            continue
        if value.startswith("{"):
            value = _path_from_json_line(manifest_path, line_number, value)
        if value:
            paths.append(Path(value))
    return paths


def build_web_api_schema() -> dict[str, object]:
    runtime_profiles = build_runtime_profiles()
    return {
        "version": "web-api-schema-v1",
        "local_only": True,
        "transport": "HTTP bound to 127.0.0.1, localhost, or ::1 unless --allow-lan is explicit.",
        "cli_exit_codes": dict(CLI_EXIT_CODES),
        "runtime_profiles": runtime_profiles,
        "endpoints": [
            {
                "path": "/api/schema",
                "method": "GET",
                "purpose": "Describe stable local API and CLI operator contracts.",
                "query": [],
                "returns": ["version", "local_only", "cli_exit_codes", "runtime_profiles", "endpoints"],
            },
            {
                "path": "/api/scan",
                "method": "POST",
                "purpose": "Run a bounded local scan and optionally save the JSON report.",
                "query": [
                    "folder",
                    "recursive",
                    "pixel",
                    "max_files",
                    "workers",
                    "max_file_bytes",
                    "per_file_timeout_seconds",
                    "audio_max_analysis_seconds",
                    "cache",
                    "progress_jsonl",
                    "save_path",
                ],
                "returns": ["summary", "items", "folder", "saved_to", "cache_path", "progress_jsonl"],
                "errors": ["error"],
            },
            {
                "path": "/api/plan",
                "method": "POST",
                "purpose": "Write resumable chunk commands for a large folder scan.",
                "query": [
                    "folder",
                    "chunk_dir",
                    "out",
                    "recursive",
                    "chunk_size",
                    "max_files",
                    "workers",
                    "max_file_bytes",
                    "per_file_timeout_seconds",
                    "audio_max_analysis_seconds",
                ],
                "returns": ["version", "chunks", "chunk_count", "merge_command", "saved_to"],
                "errors": ["error"],
            },
            {
                "path": "/api/status",
                "method": "GET",
                "purpose": "Summarize progress JSONL, cache JSON, and saved scan JSON state.",
                "query": ["progress_jsonl", "cache", "scan_json"],
                "returns": ["version", "status", "progress", "cache_items", "finish_summary"],
                "errors": ["error"],
            },
            {
                "path": "/api/result",
                "method": "GET",
                "purpose": "Open a saved local scan report for review.",
                "query": ["path"],
                "returns": ["summary", "items", "claim_consistency", "loaded_from"],
                "errors": ["error"],
            },
            {
                "path": "/api/download",
                "method": "GET",
                "purpose": "Download a saved local JSON report artifact after path-safety and report-shape checks.",
                "query": ["path"],
                "returns": ["attachment"],
                "errors": ["error"],
            },
            {
                "path": "/api/job/start",
                "method": "POST",
                "purpose": "Start a background local scan job from the same scan query fields.",
                "query": [
                    "folder",
                    "recursive",
                    "pixel",
                    "max_files",
                    "workers",
                    "max_file_bytes",
                    "per_file_timeout_seconds",
                    "audio_max_analysis_seconds",
                    "cache",
                    "progress_jsonl",
                    "save_path",
                ],
                "returns": ["job_id", "status"],
                "errors": ["error"],
            },
            {
                "path": "/api/job/status",
                "method": "GET",
                "purpose": "Poll a background local scan job.",
                "query": ["id"],
                "returns": ["id", "status", "result"],
                "errors": ["error"],
            },
        ],
    }


def _path_from_json_line(path: Path, line_number: int, value: str) -> str:
    try:
        parsed: object = json.loads(value)
    except json.JSONDecodeError as exc:
        raise InvalidManifestError(path, line_number, f"invalid JSON line: {exc.msg}") from exc
    if not isinstance(parsed, dict):
        raise InvalidManifestError(path, line_number, "JSONL path-list rows must be objects")
    payload: dict[str, object] = {str(key): item for key, item in parsed.items()}
    raw_path = payload.get("path")
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise InvalidManifestError(path, line_number, "JSONL path-list row is missing a string path")
    return raw_path.strip()
