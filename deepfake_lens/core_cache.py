from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path

from .core_models import ScanItem
from .core_paths import _display_path
from .core_serialization import _scan_item_from_json


def _duplicate_map(paths: list[Path], *, root: Path, max_file_bytes: int | None, hash_db_path: Path | None) -> dict[Path, str]:
    hash_db = _load_hash_db(hash_db_path)
    seen = hash_db.setdefault("hashes", {}) if hash_db is not None else {}
    if not isinstance(seen, dict):
        seen = {}
        if hash_db is not None:
            hash_db["hashes"] = seen
    duplicates: dict[Path, str] = {}
    for path in paths:
        if max_file_bytes is not None:
            try:
                if path.stat().st_size > max_file_bytes:
                    continue
            except OSError:
                continue
        fingerprint = _file_fingerprint(path)
        if not fingerprint:
            continue
        display_path = _display_path(path, root=root)
        if fingerprint in seen:
            duplicates[path] = str(seen[fingerprint])
        else:
            seen[fingerprint] = display_path
    if hash_db is not None:
        _write_hash_db(hash_db_path, hash_db)
    return duplicates


def _file_fingerprint(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return ""
    return digest.hexdigest()


def _load_scan_cache(cache_path: Path | None) -> dict[str, object] | None:
    if cache_path is None:
        return None
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"version": 1, "items": {}}
    if not isinstance(payload, dict):
        return {"version": 1, "items": {}}
    payload.setdefault("version", 1)
    payload.setdefault("items", {})
    return payload


def _write_scan_cache(cache_path: Path | None, cache: dict[str, object]) -> None:
    if cache_path is None:
        return
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _load_hash_db(hash_db_path: Path | None) -> dict[str, object] | None:
    if hash_db_path is None:
        return None
    try:
        payload = json.loads(hash_db_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"version": 1, "hashes": {}}
    if not isinstance(payload, dict):
        return {"version": 1, "hashes": {}}
    payload.setdefault("version", 1)
    payload.setdefault("hashes", {})
    return payload


def _write_hash_db(hash_db_path: Path | None, hash_db: dict[str, object]) -> None:
    if hash_db_path is None:
        return
    hash_db_path.parent.mkdir(parents=True, exist_ok=True)
    hash_db_path.write_text(json.dumps(hash_db, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _cache_key(
    path: Path,
    *,
    root: Path,
    text_bytes: int,
    metadata_bytes: int,
    pixel_mode: str,
    pixel_max_side: int,
    heatmaps: bool,
    model_path: Path | None,
    per_file_timeout_seconds: float | None,
    audio_max_analysis_seconds: float,
) -> str:
    try:
        stat = path.stat()
        relative = str(path.relative_to(root))
    except OSError:
        return str(path)
    fingerprint = _file_fingerprint(path)
    model_marker = str(model_path.resolve()) if model_path else ""
    return "|".join(
        [
            f"sha256:{fingerprint}" if fingerprint else relative,
            str(stat.st_size),
            str(text_bytes),
            str(metadata_bytes),
            pixel_mode,
            str(pixel_max_side),
            str(bool(heatmaps)),
            model_marker,
            str(per_file_timeout_seconds if per_file_timeout_seconds is not None else ""),
            str(audio_max_analysis_seconds),
        ]
    )


def _cache_hit_item(data: dict[str, object], path: Path, root: Path) -> ScanItem:
    item = _scan_item_from_json(data)
    return replace(item, path=_display_path(path, root=root), name=path.name, resume_status="skipped_cached_hash")
