from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path


def build_reproducibility_package(
    *,
    command: str = "",
    inputs: Sequence[Path | str] | None = None,
    artifacts: Sequence[Path | str] | None = None,
    run_id: str = "",
    cwd: Path | str | None = None,
) -> dict[str, object]:
    root = Path(cwd) if cwd else Path.cwd()
    input_records = [_path_record(path) for path in inputs or []]
    artifact_records = [_path_record(path) for path in artifacts or []]
    config_hash = _config_hash(command, input_records, artifact_records)
    generated_run_id = run_id or f"dfl-{config_hash[:12]}"
    return {
        "version": "deepfake-lens-reproducibility-package-v1",
        "run_id": generated_run_id,
        "created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "command": command,
        "git": _git_state(root),
        "environment": {
            "python_version": platform.python_version(),
            "python_executable": sys.executable,
            "platform": platform.platform(),
            "implementation": platform.python_implementation(),
        },
        "inputs": input_records,
        "artifacts": artifact_records,
        "hashes": {
            "config_hash": config_hash,
            "input_hash": _records_hash(input_records),
            "artifact_hash": _records_hash(artifact_records),
        },
        "reproduce": {
            "commands": [command] if command else [],
            "notes": [
                "Run from the recorded git commit and compare input/artifact SHA-256 values.",
                "This package is local-first and records hashes, not file contents.",
            ],
        },
    }


def build_path_fingerprint(path: Path | str) -> dict[str, object]:
    return _path_record(path)


def file_sha256(path: Path | str) -> str:
    item = Path(path)
    if not item.is_file():
        return ""
    return _file_sha256(item)


def write_reproducibility_package(
    path: Path | str,
    *,
    command: str = "",
    inputs: Sequence[Path | str] | None = None,
    artifacts: Sequence[Path | str] | None = None,
    run_id: str = "",
    cwd: Path | str | None = None,
) -> dict[str, object]:
    payload = build_reproducibility_package(command=command, inputs=inputs, artifacts=artifacts, run_id=run_id, cwd=cwd)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_reproducibility_markdown(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    hashes = _object_map(payload.get("hashes"))
    git = _object_map(payload.get("git"))
    lines = [
        "# Deepfake Lens Reproducibility Package",
        "",
        f"- Run id: `{payload.get('run_id', '')}`",
        f"- Version: `{payload.get('version', '')}`",
        f"- Command: `{payload.get('command', '')}`",
        f"- Git commit: `{git.get('commit', '')}`",
        f"- Git dirty: `{git.get('dirty', False)}`",
        f"- Config hash: `{hashes.get('config_hash', '')}`",
        "",
        "## Inputs",
        "",
    ]
    for record in _dict_rows(payload.get("inputs")):
        lines.append(f"- `{record.get('path', '')}` sha256=`{record.get('sha256', '')}`")
    lines.extend(["", "## Artifacts", ""])
    for record in _dict_rows(payload.get("artifacts")):
        lines.append(f"- `{record.get('path', '')}` sha256=`{record.get('sha256', '')}`")
    output.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _path_record(path: Path | str) -> dict[str, object]:
    item = Path(path)
    record: dict[str, object] = {"path": str(item), "exists": item.exists()}
    if not item.exists():
        record.update({"kind": "missing", "size_bytes": 0, "sha256": ""})
        return record
    if item.is_dir():
        files = sorted(child for child in item.rglob("*") if child.is_file() and not _is_generated_sidecar_file(child))
        digest = hashlib.sha256()
        total_size = 0
        for child in files:
            relative = child.relative_to(item).as_posix()
            child_hash = _file_sha256(child)
            try:
                size = child.stat().st_size
            except OSError:
                size = 0
            total_size += size
            digest.update(relative.encode("utf-8"))
            digest.update(b"\0")
            digest.update(child_hash.encode("ascii"))
            digest.update(b"\0")
        record.update({"kind": "directory", "file_count": len(files), "size_bytes": total_size, "sha256": digest.hexdigest()})
        return record
    try:
        size = item.stat().st_size
    except OSError:
        size = 0
    record.update({"kind": "file", "size_bytes": size, "sha256": _file_sha256(item)})
    return record


def _object_map(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _dict_rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [_object_map(row) for row in value if isinstance(row, dict)]


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return ""
    return digest.hexdigest()


def _is_generated_sidecar_file(path: Path) -> bool:
    return path.name in {".deepfake-lens-scan-cache.json", "SOURCE.json"} or path.name.endswith(
        (".ivy.json", ".model.json", ".audio-model.json", ".ocr.txt", ".c2pa.json", ".contentcredentials.json", ".content-credentials.json", ".provenance.json")
    )


def _config_hash(command: str, inputs: list[dict[str, object]], artifacts: list[dict[str, object]]) -> str:
    digest = hashlib.sha256()
    digest.update(command.encode("utf-8"))
    digest.update(json.dumps({"inputs": inputs, "artifacts": artifacts}, ensure_ascii=False, sort_keys=True).encode("utf-8"))
    return digest.hexdigest()


def _records_hash(records: list[dict[str, object]]) -> str:
    return hashlib.sha256(json.dumps(records, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _git_state(cwd: Path) -> dict[str, object]:
    root = _git(["rev-parse", "--show-toplevel"], cwd)
    if not root:
        return {"available": False, "commit": "", "branch": "", "dirty": False, "status": []}
    commit = _git(["rev-parse", "HEAD"], cwd)
    branch = _git(["branch", "--show-current"], cwd)
    status_text = _git(["status", "--short"], cwd)
    status = [line for line in status_text.splitlines() if line.strip()]
    return {
        "available": True,
        "root": root,
        "commit": commit,
        "branch": branch,
        "dirty": bool(status),
        "status": status[:200],
    }


def _git(args: list[str], cwd: Path) -> str:
    try:
        completed = subprocess.run(["git", *args], cwd=cwd, check=False, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if completed.returncode != 0:
        return ""
    return completed.stdout.strip()
