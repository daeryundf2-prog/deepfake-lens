from __future__ import annotations

import json
import urllib.parse
from collections import Counter
from pathlib import Path

from . import public_data_fetching as fetching
from .public_data_manifest import _write_manifest_csv
from .public_data_types import (
    AIGC_DATASET,
    HF_ROWS_BATCH_SIZE,
    HfImageRowMapper,
    HfImageRowsSummary,
    PublicDataError,
    PublicDataJsonObject,
)
from .public_data_values import _image_extension, _optional_int, _safe_path_part


def _download_hf_image_rows_sample(
    output_root: Path | str,
    *,
    dataset: str,
    dataset_url: str,
    source_name: str,
    csv_name: str,
    rows: int,
    offset: int,
    split: str,
    config: str,
    rows_url: str,
    timeout_seconds: float,
    allow_local_urls: bool,
    mapper: HfImageRowMapper,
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
        request_url = _rows_request_url(rows_url, rows=batch_rows, offset=current_offset, split=split, config=config, dataset=dataset)
        request_urls.append(request_url)
        try:
            payload = json.loads(fetching._read_url(request_url, timeout_seconds, allow_local_urls=allow_local_urls).decode("utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append({"offset": current_offset, "rows": batch_rows, "url": request_url, "error": str(exc), "stage": "rows_request"})
            break
        hf_rows = payload.get("rows", []) if isinstance(payload, dict) else []
        features = payload.get("features", []) if isinstance(payload, dict) else []
        for index, hf_row in enumerate(hf_rows[:batch_rows]):
            if not isinstance(hf_row, dict):
                continue
            row_idx = int(hf_row.get("row_idx", current_offset + index) or current_offset + index)
            row = hf_row.get("row", {})
            if not isinstance(row, dict):
                continue
            mapped = mapper(row, features)
            if mapped.get("error"):
                errors.append({"row_idx": row_idx, "error": str(mapped["error"]), "stage": "row_mapping"})
                continue
            image = mapped.get("image", {})
            src = image.get("src", "") if isinstance(image, dict) else ""
            if not src:
                errors.append({"row_idx": row_idx, "error": "missing image src", "stage": "row_mapping"})
                continue
            src_text = str(src)
            label = str(mapped.get("label") or "unknown")
            if label not in {"real", "ai"}:
                errors.append({"row_idx": row_idx, "error": "missing or unsupported label", "label": label, "stage": "row_mapping"})
                continue
            generator = str(mapped.get("generator") or ("Real" if label == "real" else "unknown-generator"))
            try:
                image_bytes, content_type = fetching._download_bytes(src_text, timeout_seconds, allow_local_urls=allow_local_urls)
            except OSError as exc:
                errors.append({"row_idx": row_idx, "src": src_text, "error": str(exc), "stage": "image_download"})
                continue

            extension = _image_extension(src_text, content_type)
            label_dir = "0_real" if label == "real" else "1_fake"
            image_path = root / split / label_dir / _safe_path_part(generator) / f"row_{row_idx:06d}{extension}"
            image_path.parent.mkdir(parents=True, exist_ok=True)
            image_path.write_bytes(image_bytes)

            width = _optional_int(image.get("width") if isinstance(image, dict) else None)
            height = _optional_int(image.get("height") if isinstance(image, dict) else None)
            relative_path = image_path.relative_to(root)
            source_label = str(mapped.get("source_label") or ("real-camera" if label == "real" else _safe_path_part(generator).lower()))
            source_family = str(mapped.get("source_family") or ("real" if label == "real" else "image-generator"))
            record: PublicDataJsonObject = {
                "path": str(relative_path),
                "image_name": str(relative_path),
                "label": label,
                "split": split,
                "source": source_name,
                "generator": generator,
                "source_label": source_label,
                "source_family": source_family,
                "source_confidence": "high",
                "width": width or "",
                "height": height or "",
                "size_bytes": len(image_bytes),
                "license": dataset_url,
                "hf_row_idx": row_idx,
                "hf_image_url": src,
            }
            for optional_key in ("uid", "artifact_labels"):
                if mapped.get(optional_key):
                    record[optional_key] = str(mapped[optional_key])
            manifest_rows.append(record)
            labels[label] += 1
            generators[generator] += 1
            extensions[extension.lstrip(".")] += 1

        remaining -= batch_rows
        current_offset += batch_rows

    csv_path = root / csv_name
    _write_manifest_csv(csv_path, manifest_rows)
    source_path = root / f"SOURCE-{_safe_path_part(source_name)}-{_safe_path_part(split)}.txt"
    source_path.write_text(
        "\n".join(
            [
                f"Dataset: {dataset_url}",
                f"Rows endpoint: {request_urls[0] if request_urls else ''}",
                f"Rows endpoint count: {len(request_urls)}",
                f"Downloaded rows: {len(manifest_rows)}",
                "Use only according to the upstream dataset card and license/terms.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return _hf_image_rows_summary(
        dataset=dataset,
        dataset_url=dataset_url,
        source_name=source_name,
        rows=rows,
        offset=offset,
        split=split,
        root=root,
        csv_path=csv_path,
        source_path=source_path,
        request_urls=request_urls,
        manifest_rows=manifest_rows,
        errors=errors,
        labels=labels,
        generators=generators,
        extensions=extensions,
    )


def _hf_image_rows_summary(
    *,
    dataset: str,
    dataset_url: str,
    source_name: str,
    rows: int,
    offset: int,
    split: str,
    root: Path,
    csv_path: Path,
    source_path: Path,
    request_urls: list[str],
    manifest_rows: list[PublicDataJsonObject],
    errors: list[PublicDataError],
    labels: Counter[str],
    generators: Counter[str],
    extensions: Counter[str],
) -> HfImageRowsSummary:
    safe_name = _safe_path_part(source_name).lower()
    return {
        "version": "deepfake-lens-public-hf-image-fetch-v1",
        "dataset": dataset,
        "dataset_url": dataset_url,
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
            "import_manifest": f"python -m deepfake_lens dataset-import {csv_path} --root {root} --preset generic --out artifacts/{safe_name}-manifest.json",
            "eval": f"python -m deepfake_lens eval {root} --pixel deep --json-out artifacts/{safe_name}-eval.json",
            "train_detector": f"python -m deepfake_lens train-detector {root} --split train --out artifacts/{safe_name}-local-pixel-detector.json --eval-split validation --eval-out artifacts/{safe_name}-holdout-eval.json",
        },
    }


def _rows_request_url(rows_url: str, *, rows: int, offset: int, split: str, config: str, dataset: str = AIGC_DATASET) -> str:
    parsed = urllib.parse.urlparse(rows_url)
    if parsed.scheme in {"file", "data"}:
        return rows_url
    query = urllib.parse.parse_qs(parsed.query)
    if "dataset" in query or "length" in query:
        return rows_url
    params = urllib.parse.urlencode({"dataset": dataset, "config": config, "split": split, "offset": offset, "length": rows})
    separator = "&" if parsed.query else "?"
    return f"{rows_url}{separator}{params}"
