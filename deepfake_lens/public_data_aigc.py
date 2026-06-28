from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from . import public_data_fetching as fetching
from .public_data_hf_rows_importer import _rows_request_url
from .public_data_manifest import _write_manifest_csv, write_public_sample_summary
from .public_data_types import (
    AIGC_DATASET,
    AIGC_DATASET_URL,
    HF_ROWS_BATCH_SIZE,
    HF_ROWS_URL,
    HfImageRowsSummary,
    PUBLIC_AIGC_CSV_NAME,
    PUBLIC_AIGC_SOURCE_NAME,
    PublicDataError,
    PublicDataJsonObject,
    PublicDataSummary,
)
from .public_data_values import _canonical_label, _feature_names, _generator_name, _image_extension, _optional_int, _safe_path_part


def download_public_aigc_sample(
    output_root: Path | str,
    *,
    rows: int = 100,
    offset: int = 0,
    split: str = "test",
    config: str = "default",
    rows_url: str = HF_ROWS_URL,
    timeout_seconds: float = 60.0,
    allow_local_urls: bool = False,
) -> HfImageRowsSummary:
    if rows < 1:
        raise ValueError("rows must be at least 1")
    if offset < 0:
        raise ValueError("offset must be non-negative")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be greater than zero")

    root = Path(output_root)
    root.mkdir(parents=True, exist_ok=True)
    manifest_rows: list[PublicDataJsonObject] = []
    errors: list[PublicDataError] = []
    labels: Counter[str] = Counter()
    generators: Counter[str] = Counter()
    extensions: Counter[str] = Counter()
    request_urls: list[str] = []

    remaining = rows
    current_offset = offset
    while remaining > 0:
        batch_rows = min(remaining, HF_ROWS_BATCH_SIZE)
        request_url = _rows_request_url(rows_url, rows=batch_rows, offset=current_offset, split=split, config=config)
        request_urls.append(request_url)
        payload = json.loads(fetching._read_url(request_url, timeout_seconds, allow_local_urls=allow_local_urls).decode("utf-8"))
        hf_rows = payload.get("rows", []) if isinstance(payload, dict) else []
        features = payload.get("features", []) if isinstance(payload, dict) else []
        label_names = _feature_names(features, "label")
        generator_names = _feature_names(features, "generator")

        for index, hf_row in enumerate(hf_rows[:batch_rows]):
            if not isinstance(hf_row, dict):
                continue
            row_idx = int(hf_row.get("row_idx", current_offset + index) or current_offset + index)
            row = hf_row.get("row", {})
            if not isinstance(row, dict):
                continue
            image = row.get("image", {})
            src = image.get("src", "") if isinstance(image, dict) else ""
            if not src:
                errors.append({"row_idx": row_idx, "error": "missing image src", "stage": "row_mapping"})
                continue

            raw_label = row.get("label")
            label = _canonical_label(raw_label, label_names)
            if label == "unknown":
                errors.append({"row_idx": row_idx, "error": "missing or unsupported label", "label": raw_label, "stage": "row_mapping"})
                continue
            generator = _generator_name(row.get("generator"), generator_names, label=label)
            try:
                image_bytes, content_type = fetching._download_bytes(str(src), timeout_seconds, allow_local_urls=allow_local_urls)
            except OSError as exc:
                errors.append({"row_idx": row_idx, "src": str(src), "error": str(exc), "stage": "image_download"})
                continue

            extension = _image_extension(str(src), content_type)
            label_dir = "0_real" if label == "real" else "1_fake"
            generator_dir = _safe_path_part(generator or ("Real" if label == "real" else "unknown-generator"))
            image_path = root / split / label_dir / generator_dir / f"row_{row_idx:06d}{extension}"
            image_path.parent.mkdir(parents=True, exist_ok=True)
            image_path.write_bytes(image_bytes)

            width = _optional_int(image.get("width") if isinstance(image, dict) else None)
            height = _optional_int(image.get("height") if isinstance(image, dict) else None)
            relative_path = image_path.relative_to(root)
            source_label = "real-camera" if label == "real" else ""
            manifest_rows.append(
                {
                    "path": str(relative_path),
                    "image_name": str(relative_path),
                    "label": label,
                    "split": split,
                    "source": PUBLIC_AIGC_SOURCE_NAME,
                    "generator": generator,
                    "source_label": source_label,
                    "source_family": "real" if label == "real" else "",
                    "source_confidence": "high",
                    "width": width or "",
                    "height": height or "",
                    "size_bytes": len(image_bytes),
                    "license": AIGC_DATASET_URL,
                    "hf_row_idx": row_idx,
                    "hf_image_url": src,
                }
            )
            labels[label] += 1
            generators[generator] += 1
            extensions[extension.lstrip(".")] += 1

        remaining -= batch_rows
        current_offset += batch_rows

    csv_path = root / PUBLIC_AIGC_CSV_NAME
    _write_manifest_csv(csv_path, manifest_rows)
    source_path = root / "SOURCE.txt"
    source_path.write_text(
        "\n".join(
            [
                f"Dataset: {AIGC_DATASET_URL}",
                f"Rows endpoint: {request_urls[0] if request_urls else ''}",
                f"Rows endpoint count: {len(request_urls)}",
                f"Downloaded rows: {len(manifest_rows)}",
                "Use only according to the upstream dataset card and license/terms.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    return {
        "version": "deepfake-lens-public-aigc-fetch-v1",
        "dataset": AIGC_DATASET,
        "dataset_url": AIGC_DATASET_URL,
        "rows_url": request_urls[0] if request_urls else "",
        "rows_urls": request_urls,
        "root": str(root),
        "csv": str(csv_path),
        "source_note": str(source_path),
        "requested_rows": rows,
        "offset": offset,
        "split": split,
        "downloaded": len(manifest_rows),
        "errors": errors,
        "labels": dict(sorted(labels.items())),
        "generators": dict(sorted(generators.items())),
        "extensions": dict(sorted(extensions.items())),
        "commands": {
            "import_manifest": f"python -m deepfake_lens dataset-import {csv_path} --root {root} --preset aigc --out artifacts/aigc-manifest.json",
            "eval": f"python -m deepfake_lens eval {root} --manifest artifacts/aigc-manifest.json --pixel deep --json-out artifacts/aigc-eval.json",
            "calibrate": f"python -m deepfake_lens calibrate {root} --manifest artifacts/aigc-manifest.json --pixel deep --out artifacts/aigc-calibration.json --report-out artifacts/aigc-calibration-report.json",
            "public_smoke_report": "python -m deepfake_lens public-smoke-report --eval artifacts/aigc-eval.json --out artifacts/aigc-smoke.json --md-out artifacts/aigc-smoke.md",
        },
    }


def write_public_aigc_sample_summary(path: Path | str, payload: PublicDataSummary) -> None:
    write_public_sample_summary(path, payload)
