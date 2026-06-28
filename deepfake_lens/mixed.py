from __future__ import annotations

import json
from pathlib import Path

from .core import BatchScanSummary, RiskBand, ScanItem


def build_mixed_folder_report(summary: BatchScanSummary, items: list[ScanItem]) -> dict[str, object]:
    by_kind: dict[str, int] = {}
    by_risk: dict[str, int] = {}
    high_priority = []
    images_with_pixel = images_with_heatmap = text_items = 0
    for item in items:
        by_kind[item.kind] = by_kind.get(item.kind, 0) + 1
        risk = item.result.band.value if item.result else item.status
        by_risk[risk] = by_risk.get(risk, 0) + 1
        if item.kind == "text":
            text_items += 1
        if item.kind == "image" and item.result and item.result.pixel_analysis and item.result.pixel_analysis.available:
            images_with_pixel += 1
            if item.result.pixel_analysis.heatmap_path:
                images_with_heatmap += 1
        if item.result and item.result.band in {RiskBand.HIGH, RiskBand.MEDIUM, RiskBand.UNKNOWN}:
            signal = item.result.signals[0].title if item.result.signals else ""
            high_priority.append(
                {
                    "path": item.path,
                    "kind": item.kind,
                    "risk": item.result.band.value,
                    "risk_label": item.result.band_label,
                    "score": item.result.score,
                    "source_guess": item.result.source_guess.label,
                    "top_signal": signal,
                }
            )
    return {
        "version": "mixed-folder-report-v1",
        "summary": summary.to_json(),
        "by_kind": dict(sorted(by_kind.items())),
        "by_risk": dict(sorted(by_risk.items())),
        "coverage": {
            "text_items": text_items,
            "images_with_pixel": images_with_pixel,
            "images_with_heatmap": images_with_heatmap,
            "priority_items": len(high_priority),
        },
        "priority_items": sorted(high_priority, key=lambda row: int(row.get("score", 0) or 0), reverse=True),
    }


def write_mixed_folder_report(path: Path | str, summary: BatchScanSummary, items: list[ScanItem]) -> dict[str, object]:
    payload = build_mixed_folder_report(summary, items)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload
