from __future__ import annotations

import struct
import zlib
from pathlib import Path
from typing import Final

from scripts.headed_agbrowse_qa_types import QaCommandError


PNG_SIGNATURE: Final = b"\x89PNG\r\n\x1a\n"


def png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if not data.startswith(PNG_SIGNATURE):
        raise QaCommandError(f"screenshot is not PNG: {path}")
    offset = len(PNG_SIGNATURE)
    dimensions: tuple[int, int] | None = None
    saw_iend = False
    while offset < len(data):
        if len(data) - offset < 12:
            raise QaCommandError(f"screenshot has truncated PNG chunk: {path}")
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        chunk_end = offset + 12 + length
        if chunk_end > len(data):
            raise QaCommandError(f"screenshot has truncated PNG chunk: {path}")
        kind = data[offset + 4 : offset + 8]
        payload = data[offset + 8 : offset + 8 + length]
        expected_crc = struct.unpack(">I", data[offset + 8 + length : chunk_end])[0]
        if zlib.crc32(kind + payload) & 0xFFFFFFFF != expected_crc:
            raise QaCommandError(f"screenshot has invalid PNG CRC: {path}")
        if offset == len(PNG_SIGNATURE):
            dimensions = _ihdr_dimensions(path, kind, payload)
        if kind == b"IEND":
            if length != 0 or chunk_end != len(data):
                raise QaCommandError(f"screenshot has malformed PNG IEND: {path}")
            saw_iend = True
        offset = chunk_end
    if dimensions is None or not saw_iend:
        raise QaCommandError(f"screenshot is missing PNG IHDR or IEND: {path}")
    return dimensions


def uniform_screenshot_scale(
    actual_width: int, actual_height: int, css_width: int, css_height: int
) -> int | None:
    if css_width <= 0 or css_height <= 0:
        return None
    if actual_width % css_width or actual_height % css_height:
        return None
    width_scale = actual_width // css_width
    height_scale = actual_height // css_height
    if width_scale < 1 or width_scale != height_scale:
        return None
    return width_scale


def _ihdr_dimensions(path: Path, kind: bytes, payload: bytes) -> tuple[int, int]:
    if kind != b"IHDR" or len(payload) != 13:
        raise QaCommandError(f"screenshot has malformed PNG IHDR: {path}")
    width, height = struct.unpack(">II", payload[:8])
    if width < 1 or height < 1:
        raise QaCommandError(f"screenshot has invalid PNG dimensions: {path}")
    return width, height
