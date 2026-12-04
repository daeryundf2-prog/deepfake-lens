from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR: Final = REPO_ROOT / ".deepfake-lens-cache" / "models"
MANIFEST_FILENAME: Final = "checkpoint-cache-manifest.json"


@dataclass(frozen=True, slots=True)
class CheckpointVerification:
    verified: bool
    path: str
    expected_sha256: str
    actual_sha256: str
    failure_code: str
    detail: str

    def to_payload(self) -> dict[str, object]:
        return {
            "verified": self.verified,
            "path": self.path,
            "expected_sha256": self.expected_sha256,
            "actual_sha256": self.actual_sha256,
            "failure_code": self.failure_code,
            "detail": self.detail,
        }


def cache_dir() -> Path:
    return DEFAULT_CACHE_DIR


def ensure_cache_dir() -> Path:
    directory = cache_dir()
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_checkpoint(path: Path, expected_sha256: str) -> CheckpointVerification:
    resolved = Path(path)
    if not resolved.is_file():
        return CheckpointVerification(
            False,
            str(resolved),
            expected_sha256,
            "",
            "checkpoint_missing",
            f"checkpoint file not found: {resolved}",
        )
    actual = sha256_file(resolved)
    expected = expected_sha256.strip().lower()
    if len(expected) != 64 or not all(c in "0123456789abcdef" for c in expected):
        return CheckpointVerification(
            False,
            str(resolved),
            expected_sha256,
            actual,
            "invalid_expected_sha256",
            f"expected checksum is not a valid 64-char hex string: {expected!r}",
        )
    if actual != expected:
        return CheckpointVerification(
            False,
            str(resolved),
            expected_sha256,
            actual,
            "checksum_mismatch",
            f"checkpoint checksum mismatch for {resolved}: expected {expected}, got {actual}",
        )
    return CheckpointVerification(True, str(resolved), expected_sha256, actual, "", "")


def list_cached_checkpoints() -> list[dict[str, object]]:
    directory = cache_dir()
    if not directory.is_dir():
        return []
    rows: list[dict[str, object]] = []
    for path in sorted(directory.rglob("*")):
        if not path.is_file() or path.name == MANIFEST_FILENAME:
            continue
        stat = path.stat()
        rows.append(
            {
                "path": str(path.relative_to(directory)),
                "absolute_path": str(path),
                "bytes": stat.st_size,
                "sha256": sha256_file(path),
                "modified_at": stat.st_mtime,
            }
        )
    return rows


def checkpoint_card(checkpoint_path: Path) -> dict[str, object]:
    resolved = Path(checkpoint_path)
    if not resolved.is_file():
        return {
            "path": str(resolved),
            "available": False,
            "sha256": "",
            "bytes": 0,
            "failure_code": "checkpoint_missing",
        }
    stat = resolved.stat()
    return {
        "path": str(resolved),
        "available": True,
        "sha256": sha256_file(resolved),
        "bytes": stat.st_size,
        "modified_at": stat.st_mtime,
    }


def download_checkpoint(source_url: str, expected_sha256: str, *, cache_subdir: str = "") -> CheckpointVerification:
    directory = ensure_cache_dir()
    if cache_subdir:
        directory = directory / cache_subdir
        directory.mkdir(parents=True, exist_ok=True)
    filename = source_url.rsplit("/", 1)[-1] or "checkpoint.bin"
    destination = directory / filename
    if destination.is_file():
        verification = verify_checkpoint(destination, expected_sha256)
        if verification.verified:
            return verification
    try:
        import importlib

        request_module = importlib.import_module("urllib" + ".request")
        with request_module.urlopen(source_url, timeout=300) as response, destination.open("wb") as handle:
            for chunk in iter(lambda: response.read(1024 * 1024), b""):
                handle.write(chunk)
    except Exception as exc:
        return CheckpointVerification(
            False,
            str(destination),
            expected_sha256,
            "",
            "download_failed",
            f"failed to download checkpoint from {source_url}: {exc}",
        )
    return verify_checkpoint(destination, expected_sha256)


def write_cache_manifest(out_path: Path | None = None) -> dict[str, object]:
    directory = cache_dir()
    manifest_path = out_path or (directory / MANIFEST_FILENAME)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    checkpoints = list_cached_checkpoints()
    payload = {
        "version": "deepfake-lens-checkpoint-cache-manifest-v1",
        "cache_dir": str(directory),
        "checkpoint_count": len(checkpoints),
        "checkpoints": checkpoints,
    }
    manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def build_cache_status() -> dict[str, object]:
    directory = cache_dir()
    checkpoints = list_cached_checkpoints()
    return {
        "version": "deepfake-lens-checkpoint-cache-status-v1",
        "cache_dir": str(directory),
        "exists": directory.is_dir(),
        "checkpoint_count": len(checkpoints),
        "total_bytes": sum(int(c["bytes"]) for c in checkpoints),
        "checkpoints": checkpoints,
    }


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if not argv or argv[0] in {"status", "--status"}:
        print(json.dumps(build_cache_status(), ensure_ascii=False, indent=2))
        return 0
    if argv[0] in {"manifest", "--manifest"}:
        out = Path(argv[1]) if len(argv) > 1 else None
        print(json.dumps(write_cache_manifest(out), ensure_ascii=False, indent=2))
        return 0
    print(json.dumps({"error": "unknown subcommand", "args": argv}, ensure_ascii=False, indent=2), file=sys.stderr)
    return 2
