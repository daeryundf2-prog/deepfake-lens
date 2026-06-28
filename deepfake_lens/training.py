from __future__ import annotations

import json
from pathlib import Path

from .datasets import discover_dataset, is_positive_label, load_dataset_manifest

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def build_neural_training_plan(
    root: Path | str,
    *,
    output_dir: Path | str,
    architecture: str = "convnext_tiny",
    image_size: int = 224,
    epochs: int = 10,
    manifest_path: Path | str | None = None,
) -> dict[str, object]:
    summary, records = (
        load_dataset_manifest(manifest_path, root=root)
        if manifest_path
        else discover_dataset(root)
    )
    output_path = Path(output_dir)
    class_counts: dict[str, int] = {}
    source_counts: dict[str, int] = {}
    source_label_counts: dict[str, int] = {}
    image_source_label_counts: dict[str, int] = {}
    source_family_counts: dict[str, int] = {}
    split_counts: dict[str, int] = {}
    for record in records:
        class_counts[record.label] = class_counts.get(record.label, 0) + 1
        source_counts[record.source] = source_counts.get(record.source, 0) + 1
        if record.source_label:
            source_label_counts[record.source_label] = source_label_counts.get(record.source_label, 0) + 1
            if Path(record.path).suffix.lower() in IMAGE_EXTENSIONS:
                image_source_label_counts[record.source_label] = image_source_label_counts.get(record.source_label, 0) + 1
        if record.source_family:
            source_family_counts[record.source_family] = source_family_counts.get(record.source_family, 0) + 1
        split_counts[record.split] = split_counts.get(record.split, 0) + 1
    trainable_source_labels = {
        label: count
        for label, count in image_source_label_counts.items()
        if label not in {"", "unknown-generator"} and count > 0
    }
    trainable_ai_source_labels = {
        record.source_label
        for record in records
        if Path(record.path).suffix.lower() in IMAGE_EXTENSIONS and is_positive_label(record.label) and record.source_label not in {"", "unknown-generator"}
    }
    manifest_arg = str(manifest_path) if manifest_path else "artifacts/manifest.json"
    return {
        "version": "neural-training-plan-v1",
        "root": str(Path(root)),
        "manifest_path": str(manifest_path) if manifest_path else "",
        "output_dir": str(output_path),
        "architecture": architecture,
        "image_size": image_size,
        "epochs": epochs,
        "summary": summary.to_json(),
        "class_counts": dict(sorted(class_counts.items())),
        "source_counts": dict(sorted(source_counts.items())),
        "source_label_counts": dict(sorted(source_label_counts.items())),
        "image_source_label_counts": dict(sorted(image_source_label_counts.items())),
        "source_family_counts": dict(sorted(source_family_counts.items())),
        "split_counts": dict(sorted(split_counts.items())),
        "source_attribution_training": {
            "ready": "real-camera" in image_source_label_counts and len(trainable_ai_source_labels) >= 2,
            "trainable_source_labels": dict(sorted(trainable_source_labels.items())),
            "trainable_ai_source_labels": sorted(trainable_ai_source_labels),
            "unknown_generator_records": source_label_counts.get("unknown-generator", 0),
            "notes": [
                "Source attribution training is closed-set; keep an unknown/reject path for sources not represented here.",
                "Use source_label, not free-text source, as the classifier target.",
                "Require a real-camera class plus at least two AI source labels before claiming source attribution quality.",
            ],
        },
        "artifacts": {
            "checkpoint": str(output_path / f"{architecture}.pt"),
            "onnx": str(output_path / f"{architecture}.onnx"),
            "calibration": str(output_path / "calibration.json"),
            "runtime_profile": str(output_path / "runtime-profile.json"),
            "benchmark": str(output_path / "benchmark.json"),
        },
        "commands": [
            "python -m deepfake_lens dataset <dataset> --manifest-out artifacts/manifest.json --audit-out artifacts/audit.json --split-out artifacts/split.json",
            "python -m deepfake_lens eval <dataset> --pixel deep --manifest "
            + manifest_arg
            + " --json-out artifacts/baseline-eval.json",
            "python experiments/train_detector.py --manifest "
            + manifest_arg
            + " --arch "
            + architecture
            + f" --image-size {image_size} --epochs {epochs} --out "
            + str(output_path),
            "python experiments/export_onnx.py --checkpoint "
            + str(output_path / f"{architecture}.pt")
            + " --out "
            + str(output_path / f"{architecture}.onnx"),
            "python -m deepfake_lens benchmark <dataset> --pixel-modes deep --manifest "
            + manifest_arg
            + " --model-path "
            + str(output_path / "runtime-profile.json")
            + " --json-out "
            + str(output_path / "benchmark.json"),
        ],
        "guardrails": [
            "Do not train on unknown-label files.",
            "Do not train source attribution on unknown-generator records except as a reject/unknown class.",
            "Keep real camera hard negatives that trigger false positives.",
            "Report clean and transformed robustness metrics separately.",
            "Export ONNX/TorchScript only after validation metrics are recorded.",
        ],
    }


def write_neural_training_plan(
    root: Path | str,
    output_path: Path | str,
    *,
    output_dir: Path | str,
    architecture: str = "convnext_tiny",
    image_size: int = 224,
    epochs: int = 10,
    manifest_path: Path | str | None = None,
) -> dict[str, object]:
    payload = build_neural_training_plan(
        root,
        output_dir=output_dir,
        architecture=architecture,
        image_size=image_size,
        epochs=epochs,
        manifest_path=manifest_path,
    )
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload
