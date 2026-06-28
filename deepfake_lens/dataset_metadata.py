from __future__ import annotations

import json
import re
from pathlib import Path

from .dataset_paths import _relative_parts, _relative_path
from .dataset_types import (CITATION_METADATA_FILENAMES, IMAGE_DATASET_EXTENSIONS, LICENSE_METADATA_FILENAMES, NEGATIVE_LABEL_PARTS, POSITIVE_LABEL_PARTS, SPLIT_NAMES)
from .dataset_values import (_canonical_confidence, _first_meaningful_part, _is_dataset_control_part, _label_part_index, _normalized_part, _looks_like_synthbuster, is_positive_label)
from .dataset_media import _media_for_path
from .source_registry import match_ai_source_profile

def _label_for(path: Path, root: Path) -> str:
    parts = [_normalized_part(part) for part in _relative_parts(path, root)]
    if _looks_like_synthbuster(root) and parts:
        first = parts[0]
        if first not in NEGATIVE_LABEL_PARTS and path.suffix.lower() in IMAGE_DATASET_EXTENSIONS:
            return "ai"
    if any(part in POSITIVE_LABEL_PARTS for part in parts):
        return "edited" if "edited" in parts else "ai"
    if any(part in NEGATIVE_LABEL_PARTS for part in parts):
        return "real"
    return "unknown"


def _split_for(path: Path, root: Path) -> str:
    for part in _relative_parts(path, root):
        lowered = part.lower()
        if lowered in SPLIT_NAMES:
            return "val" if lowered in {"valid", "validation"} else lowered
    return "unspecified"


def _source_for(path: Path, root: Path, label: str, split: str) -> str:
    parts = tuple(_relative_parts(path, root)[:-1])
    label_index = _label_part_index(parts)
    if label_index is not None:
        after_label = _first_meaningful_part(parts[label_index + 1 :])
        if after_label:
            return after_label
        before_label = _first_meaningful_part(reversed(parts[:label_index]))
        if before_label and label != "real":
            return before_label
        return "camera" if label == "real" else label
    for part in parts:
        lowered = _normalized_part(part)
        if _is_dataset_control_part(lowered):
            continue
        return str(part).strip() or lowered
    return label if label != "unknown" else split


def _mask_for(path: Path) -> str | None:
    candidates = [
        path.with_suffix(".mask.png"),
        path.with_suffix(path.suffix + ".mask.png"),
        path.parent / f"{path.stem}_mask.png",
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def _generator_for(path: Path, root: Path, label: str, source: str) -> str:
    if label == "real":
        return "camera" if source in {"real", "unspecified"} else source
    if label in {"ai", "edited"}:
        parts = tuple(_relative_parts(path, root)[:-1])
        label_index = _label_part_index(parts)
        if label_index is not None:
            after_label = _first_meaningful_part(parts[label_index + 1 :])
            if after_label:
                return after_label
            before_label = _first_meaningful_part(reversed(parts[:label_index]))
            if before_label:
                return before_label
        return source if _normalized_part(source) not in {"ai", "edited", "unspecified", "fake", "1-fake"} else "unknown-generator"
    parts = [_normalized_part(part) for part in _relative_parts(path, root)]
    for marker in ("sdxl", "flux", "midjourney", "imagen", "dalle", "ideogram", "comfyui", "a1111"):
        if marker in parts:
            return marker
    return ""


def _source_identity_for(path: Path, root: Path, *, label: str, source: str, generator: str) -> tuple[str, str, str]:
    if label == "real":
        return "real-camera", "real", "high"

    evidence = {
        "file.name": path.name,
        "file.relative_path": _relative_path(path, root),
        "dataset.source": source,
        "dataset.generator": generator,
        "dataset.label": label,
    }
    evidence.update(_read_source_sidecar(path))
    match = match_ai_source_profile(evidence, media=_media_for_path(path))
    if match:
        return str(match.get("key", "")), str(match.get("family", "")), _canonical_confidence(str(match.get("confidence", "unknown")))

    fallback = _normalized_source_label(generator) or _normalized_source_label(source)
    if is_positive_label(label):
        if fallback and fallback not in {"ai", "edited", "generated", "synthetic", "fake", "deepfake", "unknown-generator"}:
            return fallback, "unmapped-generator", "medium"
        return "unknown-generator", "unknown-generator", "unknown"
    return "", "", "unknown"


def _read_source_sidecar(path: Path) -> dict[str, str]:
    candidates = [
        path.with_suffix(path.suffix + ".source.json"),
        path.with_suffix(".source.json"),
        path.with_suffix(path.suffix + ".source.txt"),
        path.with_suffix(".source.txt"),
    ]
    for candidate in candidates:
        if not candidate.exists():
            continue
        try:
            text = candidate.read_text(encoding="utf-8")[:16 * 1024]
        except OSError:
            continue
        if candidate.suffix.lower() == ".json":
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                return {"sidecar.source_text": text}
            if isinstance(payload, dict):
                return {f"sidecar.{key}": str(value) for key, value in payload.items() if isinstance(value, (str, int, float, bool))}
        return {"sidecar.source_text": text}
    return {}


def _normalized_source_label(value: str) -> str:
    lowered = value.strip().lower()
    if not lowered:
        return ""
    return re.sub(r"[^a-z0-9]+", "-", lowered).strip("-")


def _license_for(path: Path, root: Path) -> str:
    metadata_value = _local_metadata_value(
        path,
        root,
        keys=("license", "license_name", "license_url", "terms"),
        filenames=LICENSE_METADATA_FILENAMES,
    )
    if metadata_value:
        return metadata_value
    for parent in [path.parent, *path.parents]:
        if root not in parent.parents and parent != root:
            continue
        for name in LICENSE_METADATA_FILENAMES:
            candidate = parent / name
            if candidate.exists():
                return str(candidate)
        if parent == root:
            break
    return ""


def _citation_for(path: Path, root: Path) -> str:
    metadata_value = _local_metadata_value(
        path,
        root,
        keys=("citation_url", "citation", "source_url", "dataset_url"),
        filenames=CITATION_METADATA_FILENAMES,
    )
    if metadata_value:
        return metadata_value
    for candidate in _local_metadata_candidates(path, root, CITATION_METADATA_FILENAMES):
        if candidate.exists():
            return str(candidate)
    return ""


def _local_metadata_value(path: Path, root: Path, *, keys: tuple[str, ...], filenames: tuple[str, ...]) -> str:
    for candidate in _local_metadata_candidates(path, root, filenames):
        if not candidate.exists():
            continue
        if candidate.suffix.lower() == ".json":
            value = _json_metadata_value(candidate, keys)
            if value:
                return value
        if candidate.suffix.lower() in {".txt", ".md", ".cff"}:
            value = _text_metadata_value(candidate, keys)
            if value:
                return value
    return ""


def _json_metadata_value(path: Path, keys: tuple[str, ...]) -> str:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    for key in keys:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _text_metadata_value(path: Path, keys: tuple[str, ...]) -> str:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    wanted = {key.lower().replace("_", "-") for key in keys}
    for line in lines:
        key, separator, value = line.partition(":")
        normalized_key = key.strip().lower().replace("_", "-")
        if separator and normalized_key in wanted and value.strip():
            return value.strip()
    return ""


def _local_metadata_candidates(path: Path, root: Path, filenames: tuple[str, ...]) -> list[Path]:
    candidates: list[Path] = []
    for parent in [path.parent, *path.parents]:
        if root not in parent.parents and parent != root:
            continue
        candidates.extend(parent / name for name in filenames)
        if parent == root:
            break
    return candidates
