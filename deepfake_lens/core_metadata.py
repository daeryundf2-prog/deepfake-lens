from __future__ import annotations

import json
import re
from pathlib import Path

from .core_models import DEFAULT_METADATA_BYTES, DEFAULT_TEXT_BYTES, ClassificationResult
from .core_paths import _read_prefix
from .core_text import analyze_text
from .json_types import object_rows, object_value
from .png import read_png_dimensions, read_png_metadata


def _read_ocr_sidecar(path: Path) -> ClassificationResult | None:
    candidates = [
        path.with_suffix(path.suffix + ".ocr.txt"),
        path.with_suffix(".ocr.txt"),
        path.parent / f"{path.stem}.ocr.txt",
    ]
    for candidate in candidates:
        if not candidate.exists():
            continue
        try:
            text = candidate.read_text(encoding="utf-8")[:DEFAULT_TEXT_BYTES]
        except OSError:
            continue
        return analyze_text(text)
    return None


def _image_context_metadata(path: Path, *, root: Path | None, include_path_context: bool = True) -> dict[str, str]:
    metadata = {}
    if include_path_context:
        metadata.update(
            {
                "file.name": path.name,
                "file.stem": path.stem,
            }
        )
        if root:
            try:
                metadata["file.relative_path"] = str(path.relative_to(root))
            except ValueError:
                metadata["file.path"] = str(path)
        else:
            metadata["file.path"] = str(path)
    metadata.update(_read_source_sidecar(path))
    return metadata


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


def _flatten_audio_metadata(audio_metadata: dict[str, object]) -> dict[str, str]:
    flattened: dict[str, str] = {}
    for key in ("status", "duration_seconds", "sample_rate", "channels", "codec_name", "bit_rate"):
        value = audio_metadata.get(key)
        if value not in (None, ""):
            flattened[f"audio.{key}"] = str(value)
    fmt = object_value(audio_metadata.get("format"))
    for key in ("format_name", "format_long_name", "duration", "bit_rate"):
        value = fmt.get(key)
        if value not in (None, ""):
            flattened[f"audio.format.{key}"] = str(value)
    tags = object_value(audio_metadata.get("tags"))
    for key, value in tags.items():
        flattened[f"audio.tags.{key}"] = str(value)
    for index, stream in enumerate(object_rows(audio_metadata.get("streams"))):
        for key in ("codec_name", "codec_long_name", "sample_rate", "channels", "channel_layout", "duration", "bit_rate"):
            value = stream.get(key)
            if value not in (None, ""):
                flattened[f"audio.stream.{index}.{key}"] = str(value)
    return flattened


def read_image_metadata(path: Path, *, metadata_bytes: int = DEFAULT_METADATA_BYTES) -> tuple[dict[str, str], tuple[int, int] | None]:
    data = _read_prefix(path, metadata_bytes)
    metadata: dict[str, str] = {}
    dimensions: tuple[int, int] | None = None

    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        metadata.update(read_png_metadata(data))
        dimensions = read_png_dimensions(data)
    elif data.startswith(b"\xff\xd8"):
        dimensions = _read_jpeg_dimensions(data)
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        dimensions = _read_webp_dimensions(data)

    header_text = _extract_header_text(data)
    if header_text:
        metadata["header.text"] = header_text
    return metadata, dimensions


def _heatmap_path_for(path: Path, *, root: Path | None, heatmap_dir: Path | None) -> Path:
    output_root = heatmap_dir or path.parent / "deepfake_lens_heatmaps"
    try:
        relative = path.relative_to(root) if root else Path(path.name)
    except ValueError:
        relative = Path(path.name)
    safe_parts = [part.replace("/", "_").replace("\\", "_") for part in relative.parts]
    output_name = "__".join(safe_parts) + ".heatmap.png"
    return output_root / output_name


def _extract_header_text(data: bytes) -> str:
    text = data.decode("latin-1", errors="ignore")
    strings = re.findall(r"[ -~]{4,}", text)
    useful = [item for item in strings if any(marker in item.lower() for marker in ["prompt", "seed", "sampler", "stable", "comfy", "midjourney", "openai", "firefly", "runway", "novelai", "leonardo"])]
    return "\n".join(useful[:80])


def _read_jpeg_dimensions(data: bytes) -> tuple[int, int] | None:
    if len(data) < 4 or not data.startswith(b"\xff\xd8"):
        return None
    offset = 2
    sof_markers = set(range(0xC0, 0xC4)) | set(range(0xC5, 0xC8)) | set(range(0xC9, 0xCC)) | set(range(0xCD, 0xD0))
    while offset + 9 < len(data):
        if data[offset] != 0xFF:
            offset += 1
            continue
        while offset < len(data) and data[offset] == 0xFF:
            offset += 1
        if offset >= len(data):
            return None
        marker = data[offset]
        offset += 1
        if marker in {0xD8, 0xD9, 0x01} or 0xD0 <= marker <= 0xD7:
            continue
        if offset + 2 > len(data):
            return None
        segment_length = int.from_bytes(data[offset : offset + 2], "big")
        if segment_length < 2 or offset + segment_length > len(data):
            return None
        if marker in sof_markers and segment_length >= 7:
            height = int.from_bytes(data[offset + 3 : offset + 5], "big")
            width = int.from_bytes(data[offset + 5 : offset + 7], "big")
            return width, height
        offset += segment_length
    return None


def _read_webp_dimensions(data: bytes) -> tuple[int, int] | None:
    if len(data) < 30 or not (data.startswith(b"RIFF") and data[8:12] == b"WEBP"):
        return None
    offset = 12
    while offset + 8 <= len(data):
        chunk_type = data[offset : offset + 4]
        chunk_size = int.from_bytes(data[offset + 4 : offset + 8], "little")
        chunk_start = offset + 8
        if chunk_start + chunk_size > len(data):
            return None
        chunk = data[chunk_start : chunk_start + chunk_size]
        if chunk_type == b"VP8X" and len(chunk) >= 10:
            width = 1 + int.from_bytes(chunk[4:7], "little")
            height = 1 + int.from_bytes(chunk[7:10], "little")
            return width, height
        offset = chunk_start + chunk_size + (chunk_size % 2)
    return None
