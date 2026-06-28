from __future__ import annotations

import json
from html import escape
from pathlib import Path
from typing import Any

from .pixel import _load_raster


LOCALIZATION_PATCH_MANIFEST_VERSION = "localization-patch-manifest-v1"


def score_heatmap_against_mask(
    heatmap_path: Path | str,
    mask_path: Path | str,
    *,
    heatmap_threshold: int = 96,
    mask_threshold: int = 1,
) -> dict[str, Any]:
    heatmap, heatmap_limitations = _load_raster(Path(heatmap_path), max_side=512)
    mask, mask_limitations = _load_raster(Path(mask_path), max_side=512)
    if heatmap is None or mask is None:
        return {
            "available": False,
            "iou": 0.0,
            "dice": 0.0,
            "error": "; ".join([*heatmap_limitations, *mask_limitations]),
        }

    heatmap_bits = _binary_luminance(heatmap.pixels, threshold=heatmap_threshold)
    mask_bits = _binary_luminance(mask.pixels, threshold=mask_threshold)
    if heatmap.width != mask.width or heatmap.height != mask.height:
        heatmap_bits = _resample_bits(heatmap_bits, heatmap.width, heatmap.height, mask.width, mask.height)

    intersection = sum(1 for predicted, truth in zip(heatmap_bits, mask_bits) if predicted and truth)
    predicted_count = sum(1 for value in heatmap_bits if value)
    mask_count = sum(1 for value in mask_bits if value)
    union = predicted_count + mask_count - intersection
    dice_denominator = predicted_count + mask_count
    return {
        "available": True,
        "iou": intersection / max(1, union),
        "dice": 2 * intersection / max(1, dice_denominator),
        "intersection_pixels": intersection,
        "heatmap_pixels": predicted_count,
        "mask_pixels": mask_count,
        "heatmap_threshold": heatmap_threshold,
        "mask_threshold": mask_threshold,
    }


def summarize_localization(rows: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = [row["localization"] for row in rows if isinstance(row.get("localization"), dict) and row["localization"].get("available")]
    if not metrics:
        return {"samples": 0, "mean_iou": None, "mean_dice": None, "status": "unavailable", "reason": "no rows with both heatmap and mask"}
    return {
        "samples": len(metrics),
        "mean_iou": sum(float(metric.get("iou", 0.0) or 0.0) for metric in metrics) / len(metrics),
        "mean_dice": sum(float(metric.get("dice", 0.0) or 0.0) for metric in metrics) / len(metrics),
        "status": "available",
    }


def build_localization_benchmark(payload: dict[str, Any]) -> dict[str, Any]:
    rows = []
    for row in payload.get("items", []):
        if not isinstance(row, dict):
            continue
        loc = row.get("localization", {}) if isinstance(row.get("localization"), dict) else {}
        if not loc:
            continue
        rows.append(
            {
                "path": row.get("path", ""),
                "label": row.get("label", ""),
                "predicted": row.get("predicted", ""),
                "score": row.get("score", 0),
                "mask_path": row.get("mask_path", ""),
                "heatmap_path": row.get("heatmap_path", ""),
                **loc,
            }
        )
    return {
        "version": "localization-benchmark-v1",
        "summary": summarize_localization([{"localization": row} for row in rows]),
        "by_label": _localization_group(rows, "label"),
        "by_predicted": _localization_group(rows, "predicted"),
        "rows": rows,
        "notes": [
            "IoU/Dice are only reported for samples with both mask_path and generated heatmap_path.",
            "Use this report to compare pixel-level localization improvements before retraining.",
        ],
    }


def write_localization_benchmark(path: Path | str, payload: dict[str, Any]) -> dict[str, Any]:
    report = build_localization_benchmark(payload)
    write_localization_report(path, report)
    return report


def write_localization_report(path: Path | str, payload: dict[str, Any]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_patch_manifest(
    payload: dict[str, Any],
    *,
    min_tile_score: int = 48,
    top_k_per_image: int = 4,
) -> dict[str, Any]:
    threshold = max(0, min(100, int(min_tile_score)))
    limit = max(1, int(top_k_per_image))
    patches: list[dict[str, Any]] = []
    images_with_tiles = 0
    for row in payload.get("items", []):
        if not isinstance(row, dict):
            continue
        tiles = [tile for tile in row.get("tile_map", []) if isinstance(tile, dict)]
        selected = [tile for tile in tiles if int(float(tile.get("score", 0) or 0)) >= threshold][:limit]
        if not selected:
            continue
        images_with_tiles += 1
        for tile in selected:
            patch_id = f"patch-{len(patches) + 1:06d}"
            patches.append(_patch_row(patch_id, row, tile))
    return {
        "version": LOCALIZATION_PATCH_MANIFEST_VERSION,
        "source_eval_version": str(payload.get("version", "eval-dataset-v1")),
        "root": str(payload.get("dataset", {}).get("root", "")) if isinstance(payload.get("dataset"), dict) else "",
        "manifest_path": str(payload.get("manifest_path", "") or ""),
        "threshold": int(payload.get("threshold", 0) or 0),
        "parameters": {
            "min_tile_score": threshold,
            "top_k_per_image": limit,
        },
        "summary": {
            "images": sum(1 for row in payload.get("items", []) if isinstance(row, dict)),
            "images_with_tiles": images_with_tiles,
            "patches": len(patches),
            "by_case": _count_by(patches, "case"),
            "by_label": _count_by(patches, "label"),
        },
        "patches": patches,
        "notes": [
            "Coordinates are derived from the resized analysis raster unless original_coordinates is present.",
            "Use patches as review and hard-example mining hints, not as standalone ground truth.",
        ],
    }


def write_patch_manifest(
    path: Path | str,
    payload: dict[str, Any],
    *,
    min_tile_score: int = 48,
    top_k_per_image: int = 4,
) -> dict[str, Any]:
    report = build_patch_manifest(payload, min_tile_score=min_tile_score, top_k_per_image=top_k_per_image)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def write_patch_manifest_html(path: Path | str, payload: dict[str, Any], *, redact_paths: bool = False) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    rows = "\n".join(_patch_html_row(row, redact_paths=redact_paths) for row in payload.get("patches", []) if isinstance(row, dict))
    summary = payload.get("summary", {}) if isinstance(payload.get("summary"), dict) else {}
    body = f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <title>Deepfake Lens Patch Manifest</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; margin: 32px; color: #1f2933; }}
    table {{ border-collapse: collapse; width: 100%; margin-top: 16px; }}
    th, td {{ border-bottom: 1px solid #d8dee9; padding: 8px; text-align: left; vertical-align: top; }}
    th {{ background: #f5f7fa; }}
    code {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
  </style>
</head>
<body>
  <h1>Deepfake Lens Patch Manifest</h1>
  <p>patches={escape(str(summary.get("patches", 0)))}, images_with_tiles={escape(str(summary.get("images_with_tiles", 0)))}</p>
  <table>
    <thead><tr><th>id</th><th>case</th><th>label</th><th>predicted</th><th>tile</th><th>original</th><th>file</th><th>heatmap</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
</body>
</html>
"""
    output.write_text(body, encoding="utf-8")


def _patch_row(patch_id: str, row: dict[str, Any], tile: dict[str, Any]) -> dict[str, Any]:
    coordinates = _coordinates(tile)
    original_coordinates = _original_coordinates(coordinates, tile, row)
    case = _case_for(row)
    return {
        "id": patch_id,
        "path": str(row.get("path", "")),
        "heatmap_path": str(row.get("heatmap_path", "") or ""),
        "mask_path": str(row.get("mask_path", "") or ""),
        "label": str(row.get("label", "unknown")),
        "predicted": str(row.get("predicted", "unknown")),
        "case": case,
        "image_score": int(row.get("score", 0) or 0),
        "tile_score": int(float(tile.get("score", 0) or 0)),
        "raw_tile_score": float(tile.get("raw_score", 0.0) or 0.0),
        "source": str(row.get("source", "unknown")),
        "split": str(row.get("split", "unspecified")),
        "coordinates": coordinates,
        "original_coordinates": original_coordinates,
        "review": {
            "status": "unreviewed",
            "note": "",
            "use_for_training": case in {"false_negative", "true_positive", "false_positive"},
        },
    }


def _coordinates(tile: dict[str, Any]) -> dict[str, int | str]:
    return {
        "x": int(tile.get("x", 0) or 0),
        "y": int(tile.get("y", 0) or 0),
        "width": int(tile.get("width", 0) or 0),
        "height": int(tile.get("height", 0) or 0),
        "coordinate_space": "analysis_raster",
    }


def _original_coordinates(coordinates: dict[str, int | str], tile: dict[str, Any], row: dict[str, Any]) -> dict[str, int | str] | None:
    image_width = _positive_int(row.get("width"))
    image_height = _positive_int(row.get("height"))
    analysis_width = _positive_int(tile.get("analysis_width"))
    analysis_height = _positive_int(tile.get("analysis_height"))
    if not (image_width and image_height and analysis_width and analysis_height):
        return None
    x = int(coordinates["x"])
    y = int(coordinates["y"])
    width = int(coordinates["width"])
    height = int(coordinates["height"])
    return {
        "x": min(image_width, round(x * image_width / analysis_width)),
        "y": min(image_height, round(y * image_height / analysis_height)),
        "width": max(1, min(image_width, round(width * image_width / analysis_width))),
        "height": max(1, min(image_height, round(height * image_height / analysis_height))),
        "coordinate_space": "original_image",
    }


def _case_for(row: dict[str, Any]) -> str:
    label = str(row.get("label", "unknown"))
    predicted = str(row.get("predicted", "unknown"))
    if label in {"ai", "edited", "fake", "synthetic", "generated", "deepfake"} and predicted == "ai":
        return "true_positive"
    if label in {"ai", "edited", "fake", "synthetic", "generated", "deepfake"}:
        return "false_negative"
    if label in {"real", "camera", "human", "authentic", "original"} and predicted == "ai":
        return "false_positive"
    if label in {"real", "camera", "human", "authentic", "original"}:
        return "true_negative"
    return "unknown"


def _count_by(rows: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        value = str(row.get(key, "unknown") or "unknown")
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def _localization_group(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if not row.get("available"):
            continue
        groups.setdefault(str(row.get(key, "unknown") or "unknown"), []).append(row)
    return {
        name: {
            "samples": len(items),
            "mean_iou": sum(float(item.get("iou", 0.0) or 0.0) for item in items) / len(items),
            "mean_dice": sum(float(item.get("dice", 0.0) or 0.0) for item in items) / len(items),
        }
        for name, items in sorted(groups.items())
        if items
    }


def _positive_int(value: object) -> int | None:
    if not isinstance(value, str | int | float):
        return None
    try:
        integer = int(value or 0)
    except (TypeError, ValueError):
        return None
    return integer if integer > 0 else None


def _patch_html_row(row: dict[str, Any], *, redact_paths: bool) -> str:
    coordinates = row.get("coordinates", {}) if isinstance(row.get("coordinates"), dict) else {}
    original = row.get("original_coordinates", {}) if isinstance(row.get("original_coordinates"), dict) else {}
    return (
        "<tr>"
        f"<td>{escape(str(row.get('id', '')))}</td>"
        f"<td>{escape(str(row.get('case', '')))}</td>"
        f"<td>{escape(str(row.get('label', '')))}</td>"
        f"<td>{escape(str(row.get('predicted', '')))}</td>"
        f"<td><code>{escape(json.dumps(coordinates, ensure_ascii=False))}</code></td>"
        f"<td><code>{escape(json.dumps(original, ensure_ascii=False))}</code></td>"
        f"<td>{escape(_display_path(str(row.get('path', '')), redact_paths=redact_paths))}</td>"
        f"<td>{escape(_display_path(str(row.get('heatmap_path', '')), redact_paths=redact_paths))}</td>"
        "</tr>"
    )


def _display_path(path: str, *, redact_paths: bool) -> str:
    if not redact_paths:
        return path
    return Path(path).name


def _binary_luminance(pixels: tuple[tuple[int, int, int], ...], *, threshold: int) -> list[bool]:
    return [((red * 0.2126) + (green * 0.7152) + (blue * 0.0722)) >= threshold for red, green, blue in pixels]


def _resample_bits(bits: list[bool], width: int, height: int, target_width: int, target_height: int) -> list[bool]:
    if not bits or width <= 0 or height <= 0 or target_width <= 0 or target_height <= 0:
        return [False] * max(0, target_width * target_height)
    resampled = []
    for y in range(target_height):
        source_y = min(height - 1, int(y * height / target_height))
        for x in range(target_width):
            source_x = min(width - 1, int(x * width / target_width))
            resampled.append(bits[source_y * width + source_x])
    return resampled
