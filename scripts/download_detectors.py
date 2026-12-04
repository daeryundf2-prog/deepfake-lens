#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from deepfake_lens.checkpoint_cache import ensure_cache_dir, sha256_file

IMAGE_DETECTORS = {
    "community-forensics-vit-onnx": {
        "runtime": "onnx",
        "hf_repo": "onnx-community/CommunityForensics-DeepfakeDet-ViT-ONNX",
        "hf_filename": "onnx/model.onnx",
        "cache_subdir": "image",
    },
    "ai-source-detector-onnx": {
        "runtime": "onnx",
        "hf_repo": "onnx-community/ai-source-detector-ONNX",
        "hf_filename": "onnx/model.onnx",
        "cache_subdir": "image",
    },
    "bombek-siglip-dinov2-hf": {
        "runtime": "huggingface-image-classification",
        "hf_repo": "Bombek1/ai-image-detector-siglip-dinov2",
        "hf_filename": None,
        "cache_subdir": "image",
    },
    "xrayon-convnext-ai-images-detector": {
        "runtime": "huggingface-image-classification",
        "hf_repo": "xRayon/convnext-ai-images-detector",
        "hf_filename": None,
        "cache_subdir": "image",
    },
}

AUDIO_DETECTORS = {
    "wavlm-deepfake-audio-forensics-hf": {
        "runtime": "hf-audio-classification",
        "hf_repo": "0xmola/wavlm-deepfake-audio-forensics",
        "hf_filename": None,
        "cache_subdir": "audio",
    },
    "wav2vec-large-anti-deepfake-hf": {
        "runtime": "hf-audio-classification",
        "hf_repo": "nii-yamagishilab/wav2vec-large-anti-deepfake",
        "hf_filename": None,
        "cache_subdir": "audio",
    },
}

ALL_DETECTORS = {**IMAGE_DETECTORS, **AUDIO_DETECTORS}


def download_detector(key: str, *, cache_root: Path | None = None) -> dict[str, object]:
    spec = ALL_DETECTORS.get(key)
    if spec is None:
        return {"key": key, "status": "unknown_detector", "downloaded": False}
    base = cache_root or ensure_cache_dir()
    cache_dir = base / spec["cache_subdir"] / key
    cache_dir.mkdir(parents=True, exist_ok=True)
    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        return {"key": key, "status": "huggingface_hub_missing", "downloaded": False, "detail": "Install with: uv pip install huggingface_hub"}
    try:
        snapshot_download(
            repo_id=spec["hf_repo"],
            local_dir=str(cache_dir),
            local_dir_use_symlinks=False,
        )
        checkpoint_path = cache_dir
        if spec["hf_filename"]:
            checkpoint_path = cache_dir / spec["hf_filename"]
        sha256 = ""
        if checkpoint_path.is_file():
            sha256 = sha256_file(checkpoint_path)
        return {
            "key": key,
            "status": "downloaded",
            "downloaded": True,
            "cache_path": str(cache_dir),
            "checkpoint_path": str(checkpoint_path),
            "sha256": sha256,
            "runtime": spec["runtime"],
            "hf_repo": spec["hf_repo"],
        }
    except Exception as exc:
        return {"key": key, "status": "download_failed", "downloaded": False, "detail": str(exc)}


def download_all(*, cache_root: Path | None = None, keys: list[str] | None = None) -> dict[str, object]:
    target_keys = keys or list(ALL_DETECTORS.keys())
    results = []
    for key in target_keys:
        print(f"Downloading {key}...", file=sys.stderr)
        result = download_detector(key, cache_root=cache_root)
        results.append(result)
        status = result.get("status", "unknown")
        print(f"  {key}: {status}", file=sys.stderr)
    downloaded = sum(1 for r in results if r.get("downloaded"))
    return {
        "version": "deepfake-lens-checkpoint-download-v1",
        "total": len(target_keys),
        "downloaded": downloaded,
        "failed": len(target_keys) - downloaded,
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download open-source detector checkpoints from Hugging Face.")
    parser.add_argument("--cache-root", type=Path, help="checkpoint cache root directory")
    parser.add_argument("--keys", help="comma-separated detector keys to download (default: all)")
    parser.add_argument("--out", type=Path, help="write download report JSON")
    args = parser.parse_args(argv)
    keys = args.keys.split(",") if args.keys else None
    if keys:
        keys = [k.strip() for k in keys if k.strip()]
    report = download_all(cache_root=args.cache_root, keys=keys)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
