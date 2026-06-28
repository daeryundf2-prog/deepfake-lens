from __future__ import annotations

import csv
import json
from pathlib import Path

from .dataset_media import _dimensions_for, _media_for_path, _size_for
from .dataset_metadata import (_generator_for, _label_for, _source_for, _source_identity_for)
from .dataset_paths import _ensure_manifest_path_allowed, _resolve_manifest_path
from .dataset_types import DatasetRecord, PUBLIC_DATASET_PRESETS
from .dataset_values import (_canonical_confidence, _canonical_label, _canonical_media_type, _canonical_split, _normalized_part, _optional_int, _optional_str)

def _canonical_preset(preset: str, *, input_file: Path | None = None, root: Path | None = None) -> str:
    lowered = _normalized_part(preset or "auto")
    if lowered not in PUBLIC_DATASET_PRESETS:
        raise ValueError(f"unsupported dataset preset: {preset}")
    if lowered != "auto":
        return lowered
    markers = " ".join(str(item).lower() for item in [input_file or "", root or ""])
    if "mirage" in markers:
        return "mirage"
    if "aigc" in markers or "ai-gen" in markers:
        return "aigc"
    if "ntire" in markers or "robustaigen" in markers:
        return "ntire"
    if "synthbuster" in markers:
        return "synthbuster"
    return "generic"


def _normalize_public_manifest_row(row: dict[str, object], *, root: Path, preset: str) -> dict[str, object]:
    normalized = dict(row)
    if not normalized.get("path"):
        image_name = normalized.get("image_name") or normalized.get("image") or normalized.get("file_name")
        if isinstance(image_name, dict):
            image_name = image_name.get("path") or image_name.get("src")
        if image_name:
            normalized["path"] = str(image_name)

    raw_path = str(normalized.get("path") or "").strip()
    if preset == "ntire" and raw_path and not Path(raw_path).is_absolute() and not (root / raw_path).exists():
        candidate = Path("test_images") / raw_path
        if (root / candidate).exists() or "image_name" in normalized:
            normalized["path"] = str(candidate)
            raw_path = str(normalized.get("path") or "").strip()

    if normalized.get("label") is None or normalized.get("label") == "":
        for key in ("target", "class", "is_fake", "is_ai", "fake", "real_fake"):
            if key in normalized:
                normalized["label"] = normalized.get(key)
                break

    raw_label = normalized.get("label")
    label = _canonical_label(str(raw_label if raw_label is not None else ""))
    if label == "unknown" and raw_path:
        label = _label_for(_resolve_manifest_path(raw_path, root), root)
        if label != "unknown":
            normalized["label"] = label

    generator = _optional_str(normalized.get("generator") or normalized.get("model") or normalized.get("ai_model") or normalized.get("source_model"))
    if not generator and raw_path:
        inferred_path = _resolve_manifest_path(raw_path, root)
        source = _source_for(inferred_path, root, label, _canonical_split(str(normalized.get("split") or "unspecified")))
        generator = _generator_for(inferred_path, root, label, source)
    if generator:
        normalized["generator"] = generator
    if preset in {"aigc", "ntire", "synthbuster", "mirage"} and not normalized.get("source"):
        normalized["source"] = _public_dataset_source_name(preset)
    if label == "real":
        normalized.setdefault("source_label", "real-camera")
        normalized.setdefault("source_family", "camera")
        normalized.setdefault("source_confidence", "high")
    elif label in {"ai", "edited"} and generator:
        normalized.setdefault("source_confidence", "medium" if preset == "generic" else "high")
    return normalized


def _public_dataset_source_name(preset: str) -> str:
    return {
        "mirage": "Mirage-Test",
        "aigc": "AIGC-Detection-Benchmark",
        "ntire": "NTIRE-RobustAIGenDetection",
        "synthbuster": "Synthbuster",
    }.get(preset, "unspecified")


def _read_manifest_rows(path: Path) -> list[dict[str, object]]:
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"unsupported manifest JSON: {path}") from exc
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        records = payload.get("records", [])
        if isinstance(records, list):
            return [row for row in records if isinstance(row, dict)]
    raise ValueError("manifest import expects CSV rows, a JSON list, or JSON with a records list")


def _manifest_root(path: Path) -> Path | None:
    if path.suffix.lower() == ".csv":
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    raw_summary = payload.get("summary")
    raw_imported = payload.get("import")
    raw_review = payload.get("review")
    summary = raw_summary if isinstance(raw_summary, dict) else {}
    imported = raw_imported if isinstance(raw_imported, dict) else {}
    review = raw_review if isinstance(raw_review, dict) else {}
    value = summary.get("root") or imported.get("root") or review.get("root")
    return Path(str(value)).expanduser() if value else None


def _record_from_manifest_row(row: dict[str, object], root: Path, *, preset: str = "auto") -> DatasetRecord:
    normalized_row = _normalize_public_manifest_row(row, root=root, preset=preset)
    raw_path = str(normalized_row.get("path") or normalized_row.get("file") or normalized_row.get("filename") or "").strip()
    if not raw_path:
        raise ValueError("manifest row is missing path")
    _ensure_manifest_path_allowed(raw_path, root, field_name="path")
    path = _resolve_manifest_path(raw_path, root)
    raw_label = normalized_row.get("label")
    if raw_label is None or raw_label == "":
        raw_label = normalized_row.get("target")
    label = _canonical_label(str(raw_label if raw_label is not None else "unknown"))
    if label == "unknown":
        label = _label_for(path, root)
    split = _canonical_split(str(normalized_row.get("split") or "unspecified"))
    source = str(normalized_row.get("source") or normalized_row.get("dataset") or _source_for(path, root, label, split) or label or "unspecified").strip() or "unspecified"
    generator = _optional_str(normalized_row.get("generator") or normalized_row.get("model") or normalized_row.get("ai_model")) or _generator_for(path, root, label, source)
    explicit_source_label = _optional_str(normalized_row.get("source_label") or normalized_row.get("source_key"))
    explicit_source_family = _optional_str(normalized_row.get("source_family") or normalized_row.get("family"))
    explicit_source_confidence = _optional_str(normalized_row.get("source_confidence") or normalized_row.get("source_label_confidence"))
    width = _optional_int(normalized_row.get("width"))
    height = _optional_int(normalized_row.get("height"))
    if width is None or height is None:
        width, height = _dimensions_for(path)
    mask_path = _optional_str(normalized_row.get("mask_path") or normalized_row.get("mask"))
    if mask_path:
        _ensure_manifest_path_allowed(mask_path, root, field_name="mask_path")
    license_value = _optional_str(normalized_row.get("license") or normalized_row.get("license_path"))
    media_type = _canonical_media_type(_optional_str(normalized_row.get("media_type") or normalized_row.get("modality")) or (_media_for_path(path) or ""))
    citation_url = _optional_str(
        normalized_row.get("citation_url")
        or normalized_row.get("citation")
        or normalized_row.get("source_url")
        or normalized_row.get("dataset_url")
    )
    if not citation_url and license_value.startswith(("http://", "https://")):
        citation_url = license_value
    inferred_source_label, inferred_source_family, inferred_source_confidence = _source_identity_for(path, root, label=label, source=source, generator=generator)
    return DatasetRecord(
        str(path),
        label,
        split,
        source,
        str(_resolve_manifest_path(mask_path, root)) if mask_path else None,
        generator=generator,
        source_label=explicit_source_label or inferred_source_label,
        source_family=explicit_source_family or inferred_source_family,
        source_confidence=_canonical_confidence(explicit_source_confidence or ("high" if explicit_source_label else inferred_source_confidence)),
        media_type=media_type,
        citation_url=citation_url,
        license=license_value,
        width=width,
        height=height,
        size_bytes=_optional_int(normalized_row.get("size_bytes")) or _size_for(path),
    )
