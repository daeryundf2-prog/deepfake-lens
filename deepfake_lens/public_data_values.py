from __future__ import annotations

import re
import urllib.parse
from pathlib import Path

from .public_data_types import PublicDataJsonValue


def _feature_names(features: PublicDataJsonValue, name: str) -> list[str]:
    if not isinstance(features, list):
        return []
    for feature in features:
        if not isinstance(feature, dict) or feature.get("name") != name:
            continue
        candidates = [feature, feature.get("type", {})]
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            names = candidate.get("names")
            if isinstance(names, list):
                return [str(item) for item in names]
    return []


def _canonical_label(value: PublicDataJsonValue, names: list[str]) -> str:
    resolved = _resolve_class_name(value, names)
    lowered = resolved.strip().lower()
    if lowered in {"0", "real", "human", "camera", "natural", "authentic"}:
        return "real"
    if lowered in {"1", "fake", "ai", "synthetic", "generated", "aigc"}:
        return "ai"
    if isinstance(value, int):
        return "real" if value == 0 else "ai"
    if not lowered:
        return "unknown"
    return "real" if "real" in lowered else "ai"


def _generator_name(value: PublicDataJsonValue, names: list[str], *, label: str) -> str:
    resolved = _resolve_class_name(value, names).strip()
    if label == "real":
        return resolved if resolved and resolved.lower() != "0" else "Real"
    return resolved or "unknown-generator"


def _resolve_class_name(value: PublicDataJsonValue, names: list[str]) -> str:
    if isinstance(value, int) and 0 <= value < len(names):
        return names[value]
    if isinstance(value, str) and value.isdigit():
        index = int(value)
        if 0 <= index < len(names):
            return names[index]
    return str(value if value is not None else "").strip()


def _image_extension(url: str, content_type: str) -> str:
    suffix = Path(urllib.parse.urlparse(url).path).suffix.lower()
    if suffix in {".jpg", ".jpeg", ".png", ".webp"}:
        return ".jpg" if suffix == ".jpeg" else suffix
    lowered = content_type.lower()
    if "png" in lowered:
        return ".png"
    if "webp" in lowered:
        return ".webp"
    return ".jpg"


def _video_extension(path: str, content_type: str) -> str:
    suffix = Path(urllib.parse.urlparse(path).path).suffix.lower()
    if suffix in {".mp4", ".mov", ".webm", ".mkv"}:
        return suffix
    lowered = content_type.lower()
    if "webm" in lowered:
        return ".webm"
    if "quicktime" in lowered:
        return ".mov"
    return ".mp4"


def _safe_path_part(value: str) -> str:
    sanitized = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip()).strip(".-")
    return sanitized or "unknown-generator"


def _optional_int(value: PublicDataJsonValue) -> int | None:
    if not isinstance(value, str | int | float):
        return None
    if value in {None, ""}:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
