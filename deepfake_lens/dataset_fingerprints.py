from __future__ import annotations

import hashlib
from pathlib import Path

from .dataset_types import DatasetRecord
from .pixel import PixelRaster, _load_raster

def file_fingerprint(path: Path | str) -> str:
    digest = hashlib.sha256()
    try:
        with Path(path).open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return ""
    return digest.hexdigest()


def _duplicate_groups(records: list[DatasetRecord]) -> list[dict[str, object]]:
    by_hash: dict[str, list[DatasetRecord]] = {}
    for record in records:
        fingerprint = file_fingerprint(record.path)
        if fingerprint:
            by_hash.setdefault(fingerprint, []).append(record)
    groups = []
    for fingerprint, members in sorted(by_hash.items()):
        if len(members) < 2:
            continue
        groups.append({"fingerprint": fingerprint, "paths": [member.path for member in members], "count": len(members)})
    return groups


def _split_leakage(records: list[DatasetRecord]) -> list[dict[str, object]]:
    groups = _duplicate_groups(records)
    leaked = []
    by_path = {record.path: record for record in records}
    for group in groups:
        raw_paths = group.get("paths")
        paths = [str(path) for path in raw_paths] if isinstance(raw_paths, list) else []
        splits = sorted({by_path[path].split for path in paths if path in by_path})
        if len(splits) > 1:
            leaked.append({**group, "splits": splits})
    return leaked


def perceptual_fingerprint(path: Path | str, *, max_side: int = 64) -> str:
    if Path(path).suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
        return ""
    raster, _ = _load_raster(Path(path), max_side=max_side)
    if raster is None:
        return ""
    return _average_hash(raster)


def hamming_distance(left: str, right: str) -> int:
    if not left or not right:
        return 0
    return (int(left, 16) ^ int(right, 16)).bit_count()


def _perceptual_duplicate_groups(records: list[DatasetRecord], *, max_distance: int = 6) -> list[dict[str, object]]:
    entries = []
    for record in records:
        fingerprint = perceptual_fingerprint(record.path)
        if fingerprint:
            entries.append((record, fingerprint))
    groups: list[dict[str, object]] = []
    visited: set[int] = set()
    for index, (record, fingerprint) in enumerate(entries):
        if index in visited:
            continue
        members = [(record, fingerprint, 0)]
        visited.add(index)
        for other_index in range(index + 1, len(entries)):
            if other_index in visited:
                continue
            other, other_fingerprint = entries[other_index]
            distance = hamming_distance(fingerprint, other_fingerprint)
            if distance <= max_distance:
                members.append((other, other_fingerprint, distance))
                visited.add(other_index)
        if len(members) > 1:
            groups.append(
                {
                    "fingerprint": fingerprint,
                    "max_distance": max(distance for _, _, distance in members),
                    "paths": [member.path for member, _, _ in members],
                    "count": len(members),
                    "hashes": [member_hash for _, member_hash, _ in members],
                }
            )
    return groups


def _perceptual_split_leakage(records: list[DatasetRecord], groups: list[dict[str, object]]) -> list[dict[str, object]]:
    leaked = []
    by_path = {record.path: record for record in records}
    for group in groups:
        raw_paths = group.get("paths")
        paths = [str(path) for path in raw_paths] if isinstance(raw_paths, list) else []
        splits = sorted({by_path[path].split for path in paths if path in by_path})
        if len(splits) > 1:
            leaked.append({**group, "splits": splits})
    return leaked


def _average_hash(raster: PixelRaster, *, size: int = 8) -> str:
    values = []
    for y in range(size):
        src_y = min(raster.height - 1, int((y + 0.5) * raster.height / size))
        for x in range(size):
            src_x = min(raster.width - 1, int((x + 0.5) * raster.width / size))
            r, g, b = raster.pixels[src_y * raster.width + src_x]
            values.append(0.299 * r + 0.587 * g + 0.114 * b)
    mean = sum(values) / max(1, len(values))
    bits = 0
    for value in values:
        bits = (bits << 1) | (1 if value >= mean else 0)
    return f"{bits:016x}"


def _stable_unit_interval(seed: str, value: str) -> float:
    digest = hashlib.sha256(f"{seed}:{value}".encode("utf-8")).digest()
    number = int.from_bytes(digest[:8], "big")
    return number / float(2**64 - 1)
