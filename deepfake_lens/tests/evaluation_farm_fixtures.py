from __future__ import annotations

import hashlib
import json
import struct
import zlib
from pathlib import Path


def write_config(root: Path, manifest: Path, *, claimed_modalities: list[str]) -> Path:
    path = root / "farm-config.json"
    _ = path.write_text(json.dumps(config_payload(root, manifest, claimed_modalities=claimed_modalities), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def config_payload(root: Path, manifest: Path, *, claimed_modalities: list[str] | None = None) -> dict[str, object]:
    return {
        "version": "evaluation-farm-config-v1",
        "mode": "manual",
        "claimed_modalities": claimed_modalities or ["image"],
        "pixel_modes": ["off"],
        "max_files": 4,
        "packs": [
            pack("image-train", "image", "trainable", root, manifest, "train"),
            pack("image-heldout", "image", "held-out", root, manifest, "held-out"),
            pack("image-public-eval", "image", "evaluation-only", root, manifest, "test"),
        ],
    }


def lodo_config_payload(root: Path, manifest: Path) -> dict[str, object]:
    payload = config_payload(root, manifest)
    payload["leave_one_dataset_out"] = {
        "enabled": True,
        "required_min_recall": 0.50,
        "scenarios": [
            lodo_scenario("defactify_to_aigc", ["Defactify"], "AIGC"),
            lodo_scenario("aigc_to_defactify", ["AIGC"], "Defactify"),
            lodo_scenario("mixed_source_to_forgespectrum", ["Defactify", "AIGC"], "ForgeSpectrum"),
            lodo_scenario("mixed_source_to_project1", ["Defactify", "AIGC"], "Project1"),
            lodo_scenario("xaigd_positive_recall_only", ["Defactify"], "X-AIGD", positive_only=True),
            lodo_scenario("hard_example_regression", ["Defactify", "AIGC"], "hard-example-regression"),
        ],
    }
    return payload


def lodo_scenario(
    scenario_id: str,
    train_datasets: list[str],
    heldout_dataset: str,
    *,
    positive_only: bool = False,
) -> dict[str, object]:
    return {
        "scenario_id": scenario_id,
        "train_datasets": train_datasets,
        "heldout_dataset": heldout_dataset,
        "required": True,
        "positive_only": positive_only,
    }


def benchmark_payload(
    pack_name: str,
    *,
    recall: float,
    false_positive_rate: float | None,
    auroc: float | None,
    average_precision: float | None,
    negatives: int = 20,
    modality: str = "image",
    role: str = "held-out",
    equal_error_rate: float | None = None,
) -> dict[str, object]:
    positives = 20
    true_positive = int(round(positives * recall))
    false_negative = positives - true_positive
    false_positive = int(round(negatives * (false_positive_rate or 0.0))) if negatives else 0
    true_negative = max(0, negatives - false_positive)
    row: dict[str, object] = {
        "name": "fixture-detector",
        "profile_id": "fixture-detector",
        "samples": positives + negatives,
        "recall": recall,
        "false_positive_rate": false_positive_rate,
        "auroc": auroc,
        "average_precision": average_precision,
        "confidence_intervals": {
            "recall_95ci": [max(0.0, recall - 0.10), min(1.0, recall + 0.10)],
            "false_positive_rate_95ci": [0.0, min(1.0, (false_positive_rate or 0.0) + 0.10)],
        },
        "confusion": {
            "true_positive": true_positive,
            "false_negative": false_negative,
            "true_negative": true_negative,
            "false_positive": false_positive,
        },
    }
    if equal_error_rate is not None:
        row["equal_error_rate"] = equal_error_rate
    return {"pack_name": pack_name, "modality": modality, "role": role, "rows": [row]}


def pack(name: str, modality: str, role: str, root: Path, manifest: Path, split: str) -> dict[str, object]:
    return {
        "name": name,
        "modality": modality,
        "role": role,
        "root": str(root),
        "manifest": str(manifest),
        "split": split,
        "license": "CC-BY-4.0",
        "citation_url": "https://example.test/evaluation-farm",
        "source_terms": "fixture terms permit local eval",
    }


def write_manifest(root: Path, manifest: Path) -> None:
    records: list[dict[str, object]] = []
    for split in ["train", "held-out", "test"]:
        for label, value in [("ai", 230), ("real", 10)]:
            path = root / split / label / f"{label}.png"
            write_png(path, value)
            records.append(
                {
                    "path": str(path.relative_to(root)),
                    "media_type": "image",
                    "label": label,
                    "split": split,
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "source_label": f"{split}-{label}",
                    "source_dataset": "evaluation-farm-fixture",
                    "license": "CC-BY-4.0",
                    "citation_url": "https://example.test/evaluation-farm",
                    "label_source": "official_manifest",
                }
            )
    _ = manifest.write_text(json.dumps({"records": records}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_png(path: Path, value: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    width = 4
    height = 4
    raw = b"".join(b"\x00" + bytes([value, value, value]) * width for _ in range(height))
    payload = b"\x89PNG\r\n\x1a\n"
    payload += png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    payload += png_chunk(b"IDAT", zlib.compress(raw))
    payload += png_chunk(b"IEND", b"")
    _ = path.write_bytes(payload)


def png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def int_value(value: object) -> int:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        return int(value)
    raise AssertionError(f"expected int-compatible value, got {type(value).__name__}")
