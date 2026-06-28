from __future__ import annotations

import json
import time
import uuid
from pathlib import Path


def build_scan_job_manifest(
    folder: Path | str,
    *,
    cache_path: Path | str | None = None,
    progress_path: Path | str | None = None,
    output_path: Path | str | None = None,
    status: str = "planned",
) -> dict[str, object]:
    return {
        "version": "scan-job-manifest-v1",
        "id": uuid.uuid4().hex[:12],
        "folder": str(Path(folder)),
        "status": status,
        "created_at": time.time(),
        "cache_path": str(cache_path) if cache_path else "",
        "progress_jsonl": str(progress_path) if progress_path else "",
        "output_path": str(output_path) if output_path else "",
        "resume_command": _resume_command(folder, cache_path=cache_path, progress_path=progress_path, output_path=output_path),
    }


def write_scan_job_manifest(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_scan_job_manifest(path: Path | str) -> dict[str, object]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def append_progress(path: Path | str | None, event: str, **fields: object) -> None:
    if path is None:
        return
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = {"time": time.time(), "event": event, **fields}
    with output.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _resume_command(
    folder: Path | str,
    *,
    cache_path: Path | str | None,
    progress_path: Path | str | None,
    output_path: Path | str | None,
) -> str:
    parts = ["python -m deepfake_lens scan", str(folder), "--recursive"]
    if cache_path:
        parts.extend(["--cache", str(cache_path)])
    else:
        parts.append("--resume")
    if progress_path:
        parts.extend(["--progress-jsonl", str(progress_path)])
    if output_path:
        parts.extend(["--json-out", str(output_path)])
    return " ".join(parts)
