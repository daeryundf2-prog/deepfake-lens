#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
AUDIO_EXTENSIONS = {".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}


def build_holdout_manifest(
    data_root: Path,
    *,
    lane: str = "image",
    positive_dir: str = "ai",
    negative_dir: str = "real",
    max_per_class: int = 500,
) -> dict[str, object]:
    pos_root = data_root / positive_dir
    neg_root = data_root / negative_dir
    extensions = _extensions_for_lane(lane)
    positive_records = _scan_records(pos_root, label="ai", lane=lane, extensions=extensions, max_count=max_per_class)
    negative_records = _scan_records(neg_root, label="real", lane=lane, extensions=extensions, max_count=max_per_class)
    return {
        "version": "deepfake-lens-holdout-manifest-v1",
        "lane": lane,
        "data_root": str(data_root),
        "positive_count": len(positive_records),
        "negative_count": len(negative_records),
        "total_count": len(positive_records) + len(negative_records),
        "max_per_class": max_per_class,
        "positive_dir": positive_dir,
        "negative_dir": negative_dir,
        "records": positive_records + negative_records,
    }


def _scan_records(root: Path, *, label: str, lane: str, extensions: set[str], max_count: int) -> list[dict[str, object]]:
    if not root.is_dir():
        return []
    records: list[dict[str, object]] = []
    for path in sorted(root.rglob("*")):
        if len(records) >= max_count:
            break
        if not path.is_file() or path.suffix.lower() not in extensions:
            continue
        try:
            sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            continue
        records.append({
            "path": str(path),
            "label": label,
            "split": "test",
            "sha256": sha256,
            "bytes": path.stat().st_size,
            "lane": lane,
        })
    return records


def _extensions_for_lane(lane: str) -> set[str]:
    if lane == "image":
        return IMAGE_EXTENSIONS
    if lane == "audio":
        return AUDIO_EXTENSIONS
    if lane == "video":
        return VIDEO_EXTENSIONS
    return IMAGE_EXTENSIONS


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build holdout manifest from a labeled dataset directory.")
    parser.add_argument("data_root", type=Path, help="dataset root containing positive/negative subdirectories")
    parser.add_argument("--lane", choices=["image", "audio", "video"], default="image")
    parser.add_argument("--positive-dir", default="ai", help="subdirectory name for positive (fake) samples")
    parser.add_argument("--negative-dir", default="real", help="subdirectory name for negative (real) samples")
    parser.add_argument("--max-per-class", type=int, default=500, help="maximum samples per class (L4 requires 500)")
    parser.add_argument("--out", type=Path, required=True, help="output manifest JSON path")
    args = parser.parse_args(argv)
    manifest = build_holdout_manifest(
        args.data_root,
        lane=args.lane,
        positive_dir=args.positive_dir,
        negative_dir=args.negative_dir,
        max_per_class=args.max_per_class,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "out": str(args.out),
        "lane": manifest["lane"],
        "positive_count": manifest["positive_count"],
        "negative_count": manifest["negative_count"],
        "total": manifest["total_count"],
        "l4_eligible": manifest["positive_count"] >= 500 and manifest["negative_count"] >= 500,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
