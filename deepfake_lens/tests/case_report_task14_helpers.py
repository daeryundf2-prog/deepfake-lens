from __future__ import annotations

import zlib


def png_fixture() -> bytes:
    header = b"\x89PNG\r\n\x1a\n"
    ihdr = _chunk(b"IHDR", b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00")
    raw = b"\x00\xff\xff\xff"
    idat = _chunk(b"IDAT", zlib.compress(raw))
    return header + ihdr + idat + _chunk(b"IEND", b"")


def mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise AssertionError(f"expected mapping, got {type(value).__name__}")
    return {str(key): item for key, item in value.items()}


def rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise AssertionError(f"expected row list, got {type(value).__name__}")
    return [mapping(item) for item in value]


def strings(value: object) -> list[str]:
    if not isinstance(value, list):
        raise AssertionError(f"expected string list, got {type(value).__name__}")
    return [item for item in value if isinstance(item, str)]


def _chunk(kind: bytes, data: bytes) -> bytes:
    checksum = zlib.crc32(kind + data) & 0xFFFFFFFF
    return len(data).to_bytes(4, "big") + kind + data + checksum.to_bytes(4, "big")
