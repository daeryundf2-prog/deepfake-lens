from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .json_types import object_rows


def build_dataset_cache_manifest(config: dict[str, object]) -> dict[str, object]:
    packs = []
    for pack in object_rows(config.get("packs")):
        manifest = Path(str(pack.get("manifest", ""))).expanduser()
        packs.append(
            {
                "name": str(pack.get("name", "")),
                "modality": str(pack.get("modality", "")),
                "role": str(pack.get("role", "")),
                "root": str(pack.get("root", "")),
                "manifest": str(manifest),
                "manifest_sha256": _file_sha256(manifest),
                "license": str(pack.get("license", "")),
                "citation_url": str(pack.get("citation_url", "")),
                "source_terms": str(pack.get("source_terms", "")),
                "train_allowed": _train_allowed(pack),
                "rows": _cache_rows(manifest, Path(str(pack.get("root", ""))).expanduser()),
            }
        )
    return {"version": "evaluation-farm-cache-manifest-v1", "packs": packs}


def _train_allowed(pack: dict[str, object]) -> bool:
    return str(pack.get("role", "")) == "trainable" and bool(pack.get("license")) and "evaluation" not in str(pack.get("role", ""))


def _cache_rows(manifest: Path, root: Path) -> list[dict[str, object]]:
    if not manifest.exists():
        return []
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    return [_cache_row(row, root) for row in object_rows(payload.get("records"))]


def _cache_row(row: dict[str, object], root: Path) -> dict[str, object]:
    relative = str(row.get("path", ""))
    local = root / relative
    return {
        "path": relative,
        "sha256": str(row.get("sha256", "")) or _file_sha256(local),
        "size_bytes": local.stat().st_size if local.exists() else 0,
        "split": str(row.get("split", "")),
        "label": str(row.get("label", "")),
    }


def _file_sha256(path: Path) -> str:
    if not path.exists() or not path.is_file():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()
