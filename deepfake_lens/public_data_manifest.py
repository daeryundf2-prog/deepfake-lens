from __future__ import annotations

import csv
import json
from pathlib import Path

from .public_data_types import PublicDataJsonObject, PublicDataSummary


def write_public_sample_summary(path: Path | str, payload: PublicDataSummary) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_manifest_csv(path: Path, rows: list[PublicDataJsonObject]) -> None:
    default_fieldnames = [
        "path",
        "image_name",
        "video_name",
        "label",
        "split",
        "source",
        "generator",
        "source_label",
        "source_family",
        "source_confidence",
        "width",
        "height",
        "size_bytes",
        "license",
        "hf_row_idx",
        "hf_image_url",
        "category",
        "expected_size_bytes",
        "sha256",
        "hf_path",
        "hf_video_url",
    ]
    extras = sorted({key for row in rows for key in row if key not in default_fieldnames})
    fieldnames = default_fieldnames + extras
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
