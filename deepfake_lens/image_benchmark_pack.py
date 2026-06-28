from __future__ import annotations

import argparse
import hashlib
import json
import struct
import zlib
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from .datasets import ROBUSTNESS_TRANSFORMS
from .image_detector_candidates import image_candidate_matrix

REQUIRED_IMAGE_EVALUATION_MODES = [
    "metadata_core_heuristic",
    "pixel",
    "external_model_profile",
    "fusion_profile",
    "calibrated_fusion_profile",
]
REQUIRED_IMAGE_GENERATOR_FAMILIES = [
    "midjourney",
    "stable-diffusion-family",
    "gan-family",
    "diffusion-unseen",
    "CycleGAN",
    "GLIDE",
    "WhichFaceIsReal",
    "DALL-E 3",
    "ADM",
    "StarGAN",
    "VQDM",
    "StyleGAN2",
    "DALL-E 2",
    "BigGAN",
    "camera-real-negatives",
]


def build_image_benchmark_pack(root: Path | str) -> dict[str, object]:
    root_path = Path(root)
    media_root = root_path / "image" / "test"
    records: list[dict[str, object]] = []
    score_map: dict[str, object] = {}
    specs = _clean_specs()
    specs.extend(_robustness_specs())

    for index, spec in enumerate(specs):
        source_label = str(spec["source_label"])
        path = media_root / str(spec["transform"]) / str(spec["label"]) / f"{index:02d}-{source_label}.png"
        _write_rgb_png(path, _int(spec["value"]), index=index)
        sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        records.append(
            {
                "path": str(path.relative_to(root_path)),
                "media_type": "image",
                "label": spec["label"],
                "split": "test",
                "sha256": sha256,
                "source": spec["source"],
                "source_dataset": spec["source_dataset"],
                "generator": spec["source_label"],
                "source_label": source_label,
                "source_family": spec["source_family"],
                "source_confidence": "high",
                "license": "fixture-only-local-test",
                "citation_url": spec["citation_url"],
                "label_source": "official_manifest",
                "width": 8,
                "height": 8,
                "size_bytes": path.stat().st_size,
            }
        )
        score_map[path.name] = {
            "score": spec["external_score"],
            "source_attribution": source_label,
            "source_confidence": 0.95,
        }
        score_map[str(path)] = score_map[path.name]
        score_map[str(path.resolve())] = score_map[path.name]

    manifest_path = root_path / "manifest.json"
    external_profile = root_path / "profiles" / "external-image-sidecar.json"
    fusion_profile = root_path / "profiles" / "fusion-profile.json"
    calibrated_profile = root_path / "profiles" / "calibrated-fusion-profile.json"
    _write_json(manifest_path, {"records": records})
    _write_json(
        external_profile,
        {
            "profile_id": "wave4-controlled-sidecar",
            "candidate_key": "wave4-controlled-sidecar",
            "name": "wave4-controlled-sidecar",
            "threshold": 50,
            "score_map": score_map,
            "known_failure_cases": {
                "false_negative": "00-midjourney.png",
                "false_positive": "04-camera-real-negatives.png",
            },
        },
    )
    _write_json(
        fusion_profile,
        {
            "version": "fusion-profile-v1",
            "weights": {"metadata": 0.25, "pixel": 0.25, "external_model": 0.4, "source": 0.1},
            "threshold": 67,
            "unknown_below": 20,
        },
    )
    _write_json(
        calibrated_profile,
        {
            "version": "fusion-profile-v1",
            "weights": {"metadata": 0.15, "pixel": 0.3, "external_model": 0.45, "source": 0.1},
            "threshold": 50,
            "unknown_below": 15,
        },
    )
    metadata: dict[str, object] = {
        "version": "deepfake-lens-image-benchmark-pack-v1",
        "root": str(root_path),
        "manifest_path": str(manifest_path),
        "evaluation_modes": REQUIRED_IMAGE_EVALUATION_MODES,
        "generator_families": REQUIRED_IMAGE_GENERATOR_FAMILIES,
        "robustness_transforms": ROBUSTNESS_TRANSFORMS,
        "image_detector_candidate_matrix": image_candidate_matrix(),
        "webp_conversion_status": "not_generated_without_optional_pillow_encoder",
        "profiles": {
            "external_model_profile": str(external_profile),
            "fusion_profile": str(fusion_profile),
            "calibrated_fusion_profile": str(calibrated_profile),
        },
        "commands": _mode_commands(root_path, manifest_path, external_profile, fusion_profile, calibrated_profile),
    }
    _write_json(root_path / "pack.json", metadata)
    return metadata


def _clean_specs() -> list[dict[str, object]]:
    return [
        _spec("ai", "midjourney", "closed-diffusion", "genimage", "GenImage", 220, 30, "https://github.com/GenImage-Dataset/GenImage"),
        _spec("ai", "stable-diffusion-family", "diffusion", "ai-genbench", "AI-GenBench", 230, 90, "https://github.com/MI-BioLab/AI-GenBench"),
        _spec("ai", "gan-family", "gan", "cnn-detection-forensynths", "CNNDetection", 210, 88, "https://github.com/peterwang512/CNNDetection"),
        _spec("ai", "diffusion-unseen", "diffusion", "dire", "DIRE", 225, 86, "https://github.com/ZhendongWang6/DIRE"),
        _spec("ai", "CycleGAN", "gan", "cnn-detection-cyclegan", "CNNDetection", 208, 45, "https://github.com/peterwang512/CNNDetection"),
        _spec("ai", "GLIDE", "diffusion", "forgerynet-glide", "ForgeryNet-style-fixture", 232, 84, "https://github.com/openai/glide-text2im"),
        _spec("ai", "WhichFaceIsReal", "face-gan", "whichfaceisreal", "WhichFaceIsReal", 214, 40, "https://www.whichfaceisreal.com/"),
        _spec("ai", "DALL-E 3", "diffusion", "openai-dalle3", "DALL-E-3-fixture", 236, 87, "https://openai.com/dall-e-3"),
        _spec("ai", "ADM", "diffusion", "guided-diffusion-adm", "ADM-fixture", 226, 83, "https://github.com/openai/guided-diffusion"),
        _spec("ai", "StarGAN", "gan", "stargan", "StarGAN-fixture", 212, 42, "https://github.com/yunjey/stargan"),
        _spec("ai", "VQDM", "diffusion", "vq-diffusion", "VQDM-fixture", 228, 82, "https://github.com/microsoft/VQ-Diffusion"),
        _spec("ai", "StyleGAN2", "gan", "stylegan2", "StyleGAN2-fixture", 216, 46, "https://github.com/NVlabs/stylegan2"),
        _spec("ai", "DALL-E 2", "diffusion", "openai-dalle2", "DALL-E-2-fixture", 234, 85, "https://openai.com/dall-e-2"),
        _spec("ai", "BigGAN", "gan", "biggan", "BigGAN-fixture", 218, 44, "https://github.com/ajbrock/BigGAN-PyTorch"),
        _spec("real", "camera-real-negatives", "camera", "camera", "camera-real", 18, 80, "https://example.test/camera-real-negatives"),
    ]


def _robustness_specs() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    positives = [label for label in REQUIRED_IMAGE_GENERATOR_FAMILIES if label != "camera-real-negatives"]
    for index, transform in enumerate(ROBUSTNESS_TRANSFORMS):
        label = positives[index % len(positives)]
        rows.append(_spec("ai", label, "robust-ai-image", transform, f"robust-{label}", 190 + index, 82, "https://example.test/image-robustness", transform=transform))
        rows.append(_spec("real", "camera-real-negatives", "camera", transform, "robust-camera", 25 + index, 12, "https://example.test/image-robustness", transform=transform))
    return rows


def _spec(
    label: str,
    source_label: str,
    source_family: str,
    source: str,
    source_dataset: str,
    value: int,
    external_score: int,
    citation_url: str,
    *,
    transform: str = "clean",
) -> dict[str, object]:
    return {
        "label": label,
        "source_label": source_label,
        "source_family": source_family,
        "source": source,
        "source_dataset": source_dataset,
        "value": value,
        "external_score": external_score,
        "citation_url": citation_url,
        "transform": transform,
    }


def _mode_commands(root: Path, manifest: Path, external: Path, fusion: Path, calibrated: Path) -> dict[str, list[str]]:
    base = ["python", "-m", "deepfake_lens", "benchmark", str(root), "--manifest", str(manifest), "--split", "test"]
    return {
        "metadata_core_heuristic": [*base, "--pixel-modes", "off"],
        "pixel": [*base, "--pixel-modes", "fast"],
        "external_model_profile": [*base, "--pixel-modes", "off", "--model-path", str(external)],
        "fusion_profile": [*base, "--pixel-modes", "fast", "--model-path", str(external), "--fusion-profile", str(fusion)],
        "calibrated_fusion_profile": [*base, "--pixel-modes", "fast", "--model-path", str(external), "--fusion-profile", str(calibrated), "--auto-threshold", "--target-fpr", "0.05"],
    }


def _write_rgb_png(path: Path, value: int, *, index: int) -> None:
    _ = path.parent.mkdir(parents=True, exist_ok=True)
    width = 8
    height = 8
    rows: list[bytes] = []
    for y in range(height):
        row = bytearray(b"\x00")
        for x in range(width):
            pixel = (value + x * 3 + y * 5 + index) % 256
            row.extend((pixel, pixel, pixel))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    payload = b"\x89PNG\r\n\x1a\n"
    payload += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    payload += chunk(b"IDAT", zlib.compress(raw))
    payload += chunk(b"IEND", b"")
    _ = path.write_bytes(payload)


def _write_json(path: Path, payload: dict[str, object]) -> None:
    _ = path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _int(value: object) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float, str)):
        return int(float(value))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a local image benchmark pack fixture.")
    _ = parser.add_argument("root", type=Path)
    args = parser.parse_args(argv)
    root = cast(Path, args.root)
    print(json.dumps(build_image_benchmark_pack(root), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
