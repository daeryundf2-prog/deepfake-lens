from __future__ import annotations

import json
from pathlib import Path

from .fusion_types import FusionProfile


def attach_benchmark_matrix(payload: dict[str, object]) -> None:
    matrix_rows: list[dict[str, object]] = []
    for value in _list_value(payload.get("rows")):
        if not isinstance(value, dict):
            continue
        row = _dict_value(value)
        coverage = _dict_value(row.get("model_coverage"))
        gate = _dict_value(row.get("quality_gate"))
        matrix_rows.append(
            {
                "name": str(row.get("name", "")),
                "profile_id": str(row.get("profile_id", "")),
                "matrix_lane": str(row.get("matrix_lane", "")),
                "pixel_mode": str(row.get("pixel_mode", "")),
                "model_path": str(row.get("model_path", "")),
                "model_coverage_status": str(coverage.get("status", "")),
                "model_coverage": coverage,
                "threshold_source": str(row.get("threshold_source", "")),
                "split_filter": str(row.get("split_filter", "")),
                "claim_ceiling": str(row.get("claim_ceiling") or row.get("lane_claim_ceiling") or ""),
                "lane_claim_ceiling": str(row.get("lane_claim_ceiling", "")),
                "rank_eligible": bool(row.get("rank_eligible", True)),
                "quality_gate_status": str(gate.get("status", "")),
                "quality_gate_issues": _list_value(gate.get("issues")),
                "signal_contributions": row.get("signal_contributions", {}),
                "limitations": _list_value(row.get("limitations")),
            }
        )
    payload["benchmark_matrix"] = matrix_rows


def model_coverage_summary(value: object, *, model_path: Path | None) -> dict[str, object]:
    if model_path is None:
        return {
            "requested": False,
            "status": "not_requested",
            "model_path": "",
            "image_samples": 0,
            "available": 0,
            "unavailable": 0,
            "coverage": 0.0,
        }
    coverage = _dict_value(value)
    total = _int_value(coverage.get("image_samples"))
    available = _int_value(coverage.get("available"))
    unavailable = _int_value(coverage.get("unavailable"))
    ratio = _float_value(coverage.get("coverage"))
    if total == 0 or available == 0:
        status = "unsupported"
    elif ratio < 0.95:
        status = "partial"
    else:
        status = "available"
    return {
        "requested": True,
        "status": status,
        "model_path": str(model_path),
        "image_samples": total,
        "available": available,
        "unavailable": unavailable,
        "coverage": ratio,
        "model_names": coverage.get("model_names", {}),
        "limitation_counts": coverage.get("limitation_counts", {}),
        "unavailable_detail_counts": coverage.get("unavailable_detail_counts", {}),
    }


def matrix_lane(pixel_mode: str, model_path: Path | None, *, fusion_profile: FusionProfile | None) -> str:
    if model_path is not None and fusion_profile is not None and pixel_mode != "off":
        return "fusion-profile"
    if model_path is not None:
        return "model-profile"
    if pixel_mode == "off":
        return "metadata-only"
    return "pixel-only"


def lane_claim_ceiling(
    pixel_mode: str,
    model_path: Path | None,
    *,
    fusion_profile: FusionProfile | None,
    model_coverage: dict[str, object],
) -> str:
    if str(model_coverage.get("status")) == "unsupported":
        return "unsupported"
    if model_path is not None and fusion_profile is not None and pixel_mode != "off":
        return "L2 fusion-score-only"
    if model_path is not None:
        return _model_profile_claim_ceiling(model_path)
    if pixel_mode != "off":
        return "L2 pixel-score-only"
    return "L1 heuristic-only"


def signal_contributions(
    pixel_mode: str,
    model_path: Path | None,
    *,
    fusion_profile: FusionProfile | None,
    model_coverage: dict[str, object],
) -> dict[str, object]:
    weights = fusion_profile.weights if fusion_profile is not None else {}
    model_requested = model_path is not None
    return {
        "metadata": _signal_contribution(True, weights.get("metadata", 0.0), "metadata/core heuristics"),
        "pixel": _signal_contribution(pixel_mode != "off", weights.get("pixel", 0.0), f"pixel_mode={pixel_mode}"),
        "external_model": {
            **_signal_contribution(
                model_requested and str(model_coverage.get("status")) == "available",
                weights.get("external_model", 0.0),
                str(model_coverage.get("status") or "not_requested"),
            ),
            "coverage": _float_value(model_coverage.get("coverage")),
            "available_count": _int_value(model_coverage.get("available")),
            "total": _int_value(model_coverage.get("image_samples")),
        },
        "source": _signal_contribution(True, weights.get("source", 0.0), "source metadata/attribution hints"),
    }


def row_limitations(
    payload: dict[str, object],
    *,
    row_lane: str,
    row_claim_ceiling: str,
    model_coverage: dict[str, object],
    fusion_profile: FusionProfile | None,
) -> list[str]:
    limitations: list[str] = []
    if row_claim_ceiling == "unsupported":
        limitations.append("This row is unsupported because the requested model profile produced no available scores.")
    if row_lane == "fusion-profile" and fusion_profile is not None:
        limitations.append("Fusion contributions are configured signal weights, not causal proof of AI generation.")
        limitations.append("Fusion rows need separate held-out calibration before they can raise claim strength.")
    if row_lane == "metadata-only":
        limitations.append("Metadata/core heuristic rows are supporting evidence only.")
    for detail in _dict_value(model_coverage.get("unavailable_detail_counts")):
        limitations.append(f"model unavailable: {detail}")
    for value in _list_value(payload.get("items")):
        if not isinstance(value, dict):
            continue
        row = _dict_value(value)
        for limitation in _list_value(row.get("external_model_limitations")):
            text = str(limitation)
            if text and text not in limitations:
                limitations.append(text)
    return limitations[:8]


def quality_gate_with_issue(quality_gate: dict[str, object], issue: str, *, status: str) -> dict[str, object]:
    payload = dict(quality_gate)
    issues = [str(item) for item in _list_value(payload.get("issues"))]
    if issue not in issues:
        issues.append(issue)
    payload["issues"] = issues
    payload["status"] = status
    return payload


def _model_profile_claim_ceiling(model_path: Path) -> str:
    try:
        loaded: object = json.loads(model_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "L2 model-score-only"
    if not isinstance(loaded, dict):
        return "L2 model-score-only"
    payload = _dict_value(loaded)
    claim = str(payload.get("claim_ceiling") or "")
    return claim or "L2 model-score-only"


def _signal_contribution(available: bool, weight: float, detail: str) -> dict[str, object]:
    normalized_weight = max(0.0, float(weight))
    return {
        "available": available,
        "weight": normalized_weight,
        "fusion_weight": normalized_weight,
        "detail": detail,
    }


def _dict_value(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _list_value(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _float_value(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _int_value(value: object, default: int = 0) -> int:
    return int(round(_float_value(value, float(default))))
