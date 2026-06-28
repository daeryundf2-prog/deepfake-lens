from __future__ import annotations

import struct
import zlib
from pathlib import Path
from typing import TypeGuard

from deepfake_lens.json_types import JsonObject, int_value as json_int_value

RawObject = dict[object, object]
RawList = list[object]


def chunk(kind: bytes, data: bytes) -> bytes:
    payload = kind + data
    return struct.pack(">I", len(data)) + payload + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)


def png(*chunks: bytes) -> bytes:
    ihdr = chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    idat = chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00"))
    iend = chunk(b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + ihdr + b"".join(chunks) + idat + iend


def write_executable(path: Path, body: str) -> None:
    _ = path.write_text(body, encoding="utf-8")
    _ = path.chmod(0o755)


def dict_value(value: object) -> JsonObject:
    if _is_raw_object(value):
        return {str(key): item for key, item in value.items()}
    raise AssertionError(f"expected dict, got {type(value).__name__}")


def dict_list(value: object) -> list[JsonObject]:
    if not _is_raw_list(value):
        raise AssertionError(f"expected list[dict], got {type(value).__name__}")
    return [dict_value(item) for item in value]


def str_value(value: object) -> str:
    if isinstance(value, str):
        return value
    raise AssertionError(f"expected str, got {type(value).__name__}")


def int_value(value: object) -> int:
    if isinstance(value, int):
        return value
    parsed = json_int_value(value, default=-1)
    if parsed >= 0:
        return parsed
    raise AssertionError(f"expected int, got {type(value).__name__}")


def str_list(value: object) -> list[str]:
    if not _is_raw_list(value):
        raise AssertionError(f"expected list[str], got {type(value).__name__}")
    return [str(item) for item in value]


def _is_raw_object(value: object) -> TypeGuard[RawObject]:
    return isinstance(value, dict)


def _is_raw_list(value: object) -> TypeGuard[RawList]:
    return isinstance(value, list)
