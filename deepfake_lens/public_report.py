from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .datasets import is_negative_label, is_positive_label


def build_public_smoke_report(eval_path: Path | str, *, threshold: int | None = None) -> dict[str, Any]:
    payload = _read_json(eval_path)
    items = [row for row in payload.get("items", []) if isinstance(row, dict)] if isinstance(payload.get("items"), list) else []
    default_threshold = int(payload.get("threshold", 67) or 67)
    recommended = payload.get("recommended_calibration", {}) if isinstance(payload.get("recommended_calibration"), dict) else {}
    recommended_threshold = int(threshold if threshold is not None else recommended.get("threshold", default_threshold) or default_threshold)

    generator_rows: dict[str, list[dict[str, Any]]] = {}
    recommended_false_positives = []
    for row in items:
        label = str(row.get("label", "unknown"))
        score = _score(row)
        if is_positive_label(label):
            generator = _generator_for(row)
            generator_rows.setdefault(generator, []).append(row)
        elif is_negative_label(label) and score >= recommended_threshold:
            recommended_false_positives.append(row)

    generators = []
    active_learning_rows = []
    for generator, rows in sorted(generator_rows.items()):
        scores = [_score(row) for row in rows]
        default_detected = sum(1 for score in scores if score >= default_threshold)
        recommended_detected = sum(1 for score in scores if score >= recommended_threshold)
        missed_recommended = len(rows) - recommended_detected
        status = "detected" if recommended_detected == len(rows) else "not_detected" if recommended_detected == 0 else "partial"
        generator_summary = {
            "generator": generator,
            "samples": len(rows),
            "detected_default_threshold": default_detected,
            "missed_default_threshold": len(rows) - default_detected,
            "detected_recommended_threshold": recommended_detected,
            "missed_recommended_threshold": missed_recommended,
            "average_score": sum(scores) / max(1, len(scores)),
            "min_score": min(scores) if scores else 0,
            "max_score": max(scores) if scores else 0,
            "status": status,
        }
        generators.append(generator_summary)
        for row in sorted([item for item in rows if _score(item) < recommended_threshold], key=_score):
            active_learning_rows.append(
                {
                    "path": str(row.get("path", "")),
                    "reason": "public_aigc_false_negative",
                    "priority": "P0",
                    "expected": "ai",
                    "predicted": "real",
                    "score": _score(row),
                    "generator": generator,
                    "suggested_split": "review",
                }
            )

    priority_generators = sorted(
        generators,
        key=lambda row: (-int(row.get("missed_recommended_threshold", 0) or 0), float(row.get("average_score", 0.0) or 0.0), str(row.get("generator", ""))),
    )
    summary = {
        "items": len(items),
        "generators_total": len(generators),
        "fully_detected_generators": sum(1 for row in generators if row.get("status") == "detected"),
        "partially_detected_generators": sum(1 for row in generators if row.get("status") == "partial"),
        "not_detected_generators": sum(1 for row in generators if row.get("status") == "not_detected"),
        "default_threshold": default_threshold,
        "recommended_threshold": recommended_threshold,
        "recommended_false_positives": len(recommended_false_positives),
    }
    metrics_recommended = payload.get("metrics_at_recommended_threshold", {}) if isinstance(payload.get("metrics_at_recommended_threshold"), dict) else {}
    recall = _optional_float(metrics_recommended.get("recall"))
    raw_metrics = payload.get("metrics")
    metrics = raw_metrics if isinstance(raw_metrics, dict) else {}
    auroc = _optional_float(metrics.get("auroc"))
    action_required = bool((recall is not None and recall < 0.5) or (auroc is not None and auroc < 0.8) or summary["not_detected_generators"])

    return {
        "version": "deepfake-lens-public-smoke-report-v1",
        "input": str(eval_path),
        "summary": summary,
        "metrics": payload.get("metrics", {}),
        "metrics_at_recommended_threshold": metrics_recommended,
        "pixel_coverage": payload.get("pixel_coverage", {}),
        "runtime_environment": payload.get("runtime_environment", {}),
        "runtime_warnings": payload.get("runtime_warnings", []),
        "generators": generators,
        "active_learning": {
            "action_required": action_required,
            "prioritized_generators": priority_generators[:20],
            "manifest_rows": active_learning_rows[:200],
            "notes": [
                "Generator-level smoke results are triage evidence, not a release benchmark.",
                "Prioritize missed public AIGC generators for reviewed holdout expansion and model-backed detector training.",
            ],
        },
    }


def write_public_smoke_report(path: Path | str, eval_path: Path | str, *, threshold: int | None = None) -> dict[str, Any]:
    payload = build_public_smoke_report(eval_path, threshold=threshold)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_public_smoke_markdown(path: Path | str, payload: dict[str, Any]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    summary = payload.get("summary", {}) if isinstance(payload.get("summary"), dict) else {}
    active = payload.get("active_learning", {}) if isinstance(payload.get("active_learning"), dict) else {}
    lines = [
        "# Deepfake Lens Public AIGC Smoke Report",
        "",
        f"- Items: {summary.get('items', 0)}",
        f"- Default threshold: {summary.get('default_threshold', '')}",
        f"- Recommended threshold: {summary.get('recommended_threshold', '')}",
        f"- Fully detected generators: {summary.get('fully_detected_generators', 0)}",
        f"- Partially detected generators: {summary.get('partially_detected_generators', 0)}",
        f"- Not detected generators: {summary.get('not_detected_generators', 0)}",
        f"- Action required: {active.get('action_required', False)}",
        "",
        "## Generator Coverage",
        "",
        "| Generator | Samples | Detected | Missed | Avg Score | Status |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in payload.get("generators", []):
        if not isinstance(row, dict):
            continue
        lines.append(
            f"| {row.get('generator', '')} | {row.get('samples', 0)} | "
            f"{row.get('detected_recommended_threshold', 0)} | {row.get('missed_recommended_threshold', 0)} | "
            f"{float(row.get('average_score', 0.0) or 0.0):.1f} | {row.get('status', '')} |"
        )
    lines.extend(["", "## Active Learning Rows", "", "| Priority | Generator | Score | Path |", "| --- | --- | ---: | --- |"])
    manifest_rows = active.get("manifest_rows", []) if isinstance(active.get("manifest_rows"), list) else []
    for row in manifest_rows[:50]:
        if not isinstance(row, dict):
            continue
        lines.append(f"| {row.get('priority', '')} | {row.get('generator', '')} | {row.get('score', '')} | `{row.get('path', '')}` |")
    output.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _read_json(path: Path | str) -> dict[str, Any]:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"cannot read eval JSON: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid eval JSON: {path}") from exc
    if not isinstance(payload, dict):
        raise ValueError("eval JSON must contain an object")
    return payload


def _score(row: dict[str, Any]) -> int:
    try:
        return int(row.get("score", 0) or 0)
    except (TypeError, ValueError):
        return 0


def _generator_for(row: dict[str, Any]) -> str:
    for key in ("generator", "source_label", "source", "source_attribution_label"):
        value = str(row.get(key, "")).strip()
        if value and value not in {"unknown", "unknown-generator", "ai", "edited"}:
            return value
    return "unknown-generator"


def _optional_float(value: object) -> float | None:
    if not isinstance(value, str | int | float):
        return None
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
