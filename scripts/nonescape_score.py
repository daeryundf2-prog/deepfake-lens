#!/usr/bin/env python3
from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
VENDORED_NONESCAPE = REPO_ROOT / "third_party" / "detectors" / "Nonescape" / "python"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score one image with the vendored Nonescape classifier.")
    parser.add_argument("--image", required=True, type=Path)
    parser.add_argument("--checkpoint", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--mini", action="store_true", help="Use the EfficientNet-only mini model.")
    args = parser.parse_args(argv)

    payload = score_image(args.image, args.checkpoint, mini=args.mini)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


def score_image(image_path: Path, checkpoint_path: Path, *, mini: bool) -> dict[str, object]:
    if not image_path.exists():
        return _unavailable(f"image not found: {image_path}", failure_code="image_missing")
    if not checkpoint_path.exists():
        return _unavailable(f"Nonescape checkpoint not found: {checkpoint_path}", failure_code="checkpoint_missing")

    if str(VENDORED_NONESCAPE) not in sys.path:
        sys.path.insert(0, str(VENDORED_NONESCAPE))

    try:
        import torch
        from PIL import Image
        nonescape = importlib.import_module("nonescape")
    except Exception as exc:  # noqa: BLE001 - optional neural runtimes fail in library-specific ways.
        return _unavailable(f"Nonescape runtime dependency is unavailable: {exc}", failure_code="optional_dependency_missing")

    try:
        classifier_cls = getattr(nonescape, "NonescapeClassifierMini") if mini else getattr(nonescape, "NonescapeClassifier")
        preprocess_image = getattr(nonescape, "preprocess_image")
        model = classifier_cls.from_pretrained(str(checkpoint_path))
        model.eval()
        with Image.open(image_path) as image:
            tensor = preprocess_image(image.convert("RGB")).unsqueeze(0)
        with torch.no_grad():
            probabilities = model(tensor)[0].detach().cpu().tolist()
    except Exception as exc:  # noqa: BLE001 - optional detector APIs can fail after import.
        return _unavailable(f"Nonescape inference failed: {exc}", failure_code="runtime_error")

    authentic_probability = float(probabilities[0]) if probabilities else 0.0
    synthetic_probability = float(probabilities[1]) if len(probabilities) > 1 else max(0.0, 1.0 - authentic_probability)
    synthetic_probability = max(0.0, min(1.0, synthetic_probability))
    return {
        "available": True,
        "model": "Nonescape mini" if mini else "Nonescape full",
        "score": round(synthetic_probability * 100),
        "probability": synthetic_probability,
        "is_fake": synthetic_probability >= 0.5,
        "source_scores": {
            "authentic": authentic_probability,
            "synthetic": synthetic_probability,
        },
    }


def _unavailable(detail: str, *, failure_code: str) -> dict[str, object]:
    return {
        "available": False,
        "model": "Nonescape",
        "score": 0,
        "confidence": "unavailable",
        "detail": detail,
        "failure_code": failure_code,
        "claim_ceiling": "unsupported",
        "limitations": ["Install torch, torchvision, safetensors, and transformers; pass a local Nonescape .safetensors checkpoint."],
    }


if __name__ == "__main__":
    raise SystemExit(main())
