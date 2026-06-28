from __future__ import annotations

from pathlib import Path

from .dataset_types import IMAGE_DATASET_EXTENSIONS
from .png import read_png_dimensions

def _media_for_path(path: Path) -> str | None:
    if path.suffix.lower() in IMAGE_DATASET_EXTENSIONS:
        return "image"
    if path.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv"}:
        return "video"
    if path.suffix.lower() in {".txt", ".md"}:
        return "text"
    if path.suffix.lower() in {".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus"}:
        return "audio"
    return None


def _size_for(path: Path) -> int | None:
    try:
        return path.stat().st_size
    except OSError:
        return None


def _dimensions_for(path: Path) -> tuple[int | None, int | None]:
    try:
        with path.open("rb") as handle:
            data = handle.read(64 * 1024)
    except OSError:
        return None, None
    suffix = path.suffix.lower()
    if suffix == ".png":
        dimensions = read_png_dimensions(data[:128])
        if dimensions:
            return dimensions
    if suffix in {".jpg", ".jpeg"}:
        dimensions = _read_jpeg_dimensions(data)
        if dimensions:
            return dimensions
    if suffix == ".webp":
        dimensions = _read_webp_dimensions(data)
        if dimensions:
            return dimensions
    return None, None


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
