from __future__ import annotations

import zipfile
from collections import Counter
from pathlib import Path

from . import public_data_fetching as fetching
from .public_data_manifest import _write_manifest_csv, write_public_sample_summary
from .public_data_types import (
    PROJECT1_DATASET,
    PROJECT1_DATASET_URL,
    PROJECT1_ZIP_URL,
    PUBLIC_PROJECT1_CSV_NAME,
    PUBLIC_PROJECT1_SOURCE_NAME,
    Project1Summary,
    PublicDataError,
    PublicDataJsonObject,
    PublicDataSummary,
)
from .public_data_values import _image_extension


def download_public_project1_sample(
    output_root: Path | str,
    *,
    rows: int = 100,
    split: str = "val",
    zip_url: str = PROJECT1_ZIP_URL,
    timeout_seconds: float = 120.0,
    allow_local_urls: bool = False,
) -> Project1Summary:
    if rows < 1:
        raise ValueError("rows must be at least 1")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be greater than zero")
    if split not in {"train", "val"}:
        raise ValueError("Project1 public labels are available only for train or val")

    root = Path(output_root)
    root.mkdir(parents=True, exist_ok=True)
    zip_bytes, _ = fetching._download_bytes(zip_url, timeout_seconds, allow_local_urls=allow_local_urls)
    zip_path = root / "SOURCE-Project1-processed.zip"
    zip_path.write_bytes(zip_bytes)

    manifest_rows: list[PublicDataJsonObject] = []
    labels: Counter[str] = Counter()
    generators: Counter[str] = Counter()
    extensions: Counter[str] = Counter()
    errors: list[PublicDataError] = []

    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
        real_names = _project1_zip_members(names, split=split, label_dir="0_real")
        fake_names = _project1_zip_members(names, split=split, label_dir="1_fake")
        for index, member_name in enumerate(_round_robin_members([real_names, fake_names], limit=rows)):
            label = "real" if f"/{split}/0_real/" in member_name else "ai"
            generator = "Project1-real" if label == "real" else "Project1-ai"
            try:
                image_bytes = archive.read(member_name)
            except (KeyError, OSError) as exc:
                errors.append({"member": member_name, "error": str(exc), "stage": "zip_member"})
                continue
            extension = _image_extension(member_name, "image/png")
            target = root / split / ("0_real" if label == "real" else "1_fake") / generator / f"row_{index:06d}{extension}"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(image_bytes)
            relative_path = target.relative_to(root)
            manifest_rows.append(
                {
                    "path": str(relative_path),
                    "image_name": str(relative_path),
                    "label": label,
                    "split": split,
                    "source": PUBLIC_PROJECT1_SOURCE_NAME,
                    "generator": generator,
                    "source_label": "real-camera" if label == "real" else "project1-ai",
                    "source_family": "real" if label == "real" else "image-generator",
                    "source_confidence": "high",
                    "size_bytes": len(image_bytes),
                    "license": PROJECT1_DATASET_URL,
                    "hf_path": member_name,
                }
            )
            labels[label] += 1
            generators[generator] += 1
            extensions[extension.lstrip(".")] += 1

    csv_path = root / PUBLIC_PROJECT1_CSV_NAME
    _write_manifest_csv(csv_path, manifest_rows)
    source_path = root / "SOURCE-Project1.txt"
    source_path.write_text(
        "\n".join(
            [
                f"Dataset: {PROJECT1_DATASET_URL}",
                f"Zip source: {zip_url}",
                f"Downloaded rows: {len(manifest_rows)}",
                "Only train/val labels are public; test labels are withheld by the upstream course/Kaggle setup.",
                "Use only according to the upstream dataset card and license/terms.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return {
        "version": "deepfake-lens-public-project1-fetch-v1",
        "dataset": PROJECT1_DATASET,
        "dataset_url": PROJECT1_DATASET_URL,
        "zip_url": zip_url,
        "root": str(root),
        "csv": str(csv_path),
        "source_note": str(source_path),
        "requested_rows": rows,
        "split": split,
        "downloaded": len(manifest_rows),
        "errors": errors,
        "labels": dict(sorted(labels.items())),
        "generators": dict(sorted(generators.items())),
        "extensions": dict(sorted(extensions.items())),
        "commands": {
            "import_manifest": f"python -m deepfake_lens dataset-import {csv_path} --root {root} --preset generic --out artifacts/project1-manifest.json",
            "eval": f"python -m deepfake_lens eval {root} --pixel deep --json-out artifacts/project1-eval.json",
            "train_detector": f"python -m deepfake_lens train-detector {root} --split {split} --out artifacts/project1-local-pixel-detector.json",
        },
    }


def write_public_project1_sample_summary(path: Path | str, payload: PublicDataSummary) -> None:
    write_public_sample_summary(path, payload)


def _project1_zip_members(names: list[str], *, split: str, label_dir: str) -> list[str]:
    marker = f"/{split}/{label_dir}/"
    candidates = [name for name in names if marker in name and name.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))]
    return sorted(candidates)


def _round_robin_members(groups: list[list[str]], *, limit: int) -> list[str]:
    selected: list[str] = []
    index = 0
    while len(selected) < limit:
        added = False
        for group in groups:
            if index < len(group):
                selected.append(group[index])
                added = True
                if len(selected) >= limit:
                    break
        if not added:
            break
        index += 1
    return selected
