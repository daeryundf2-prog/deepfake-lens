from __future__ import annotations

import json
from pathlib import Path

from .dataset_discovery import discover_dataset
from .dataset_types import ROBUSTNESS_TRANSFORMS

def build_robustness_plan(root: Path | str, *, recursive: bool = True) -> dict[str, object]:
    summary, records = discover_dataset(root, recursive=recursive)
    items = []
    for record in records:
        if record.label == "unknown":
            continue
        items.append(
            {
                "path": record.path,
                "label": record.label,
                "source": record.source,
                "source_label": record.source_label,
                "source_family": record.source_family,
                "source_confidence": record.source_confidence,
                "split": record.split,
                "transforms": ROBUSTNESS_TRANSFORMS,
            }
        )
    return {
        "version": "robustness-plan-v1",
        "summary": summary.to_json(),
        "transforms": ROBUSTNESS_TRANSFORMS,
        "items": items,
        "notes": [
            "Generate these variants with an external image tool, then place them under folders named by transform.",
            "Evaluate clean and transformed folders separately to measure robustness drop.",
        ],
    }


def write_robustness_plan(root: Path | str, output_path: Path | str, *, recursive: bool = True) -> dict[str, object]:
    plan = build_robustness_plan(root, recursive=recursive)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return plan
