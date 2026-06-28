from __future__ import annotations

from typing import Final

from .json_types import JsonObject, float_value, object_value


SOURCE_EVIDENCE_LANES_VERSION: Final = "source-evidence-lanes-v1"
CANONICAL_SOURCE_LANE_ORDER: Final = (
    "metadata_provenance_source",
    "closed_set_pixel_source",
    "retrieval_fingerprint_gallery",
    "source_hint",
)


def source_metric_contract(
    metrics: JsonObject,
    calibration_metrics: JsonObject,
    confusion: dict[str, dict[str, int]],
) -> JsonObject:
    false_attribution_rate = metrics.get("open_set_false_attribution_rate")
    return {
        "macro_f1": _macro_f1(confusion),
        "false_attribution_rate": false_attribution_rate,
        "unknown_false_accept_rate": false_attribution_rate,
        "expected_calibration_error": calibration_metrics.get("expected_calibration_error"),
    }


def build_source_evidence_lanes(
    metrics: JsonObject,
    open_set_gate: JsonObject,
    heldout_claim_gate: JsonObject,
) -> JsonObject:
    allowed = bool(heldout_claim_gate.get("source_attribution_allowed", False))
    open_set_passed = bool(open_set_gate.get("passed", False))
    metadata_lane = {
        "claim_type": "possible source hint",
        "claim_ceiling": "source_hint",
        "evidence_kind": "metadata/provenance source hint",
        "allowed_without_pixel_source_gate": True,
        "limitation": "Metadata or provenance text can suggest a workflow but cannot prove generator identity by itself.",
    }
    closed_set_lane = {
        "claim_type": "calibrated model estimate",
        "claim_ceiling": "source_attribution" if allowed else "source_hint",
        "evidence_kind": "closed-set pixel source classification",
        "requires_open_set_gate": True,
        "open_set_gate_passed": open_set_passed,
        "source_attribution_allowed": allowed,
        "metrics": {
            "top1_accuracy": metrics.get("top1_accuracy"),
            "macro_f1": metrics.get("macro_f1"),
            "classified_rate": metrics.get("classified_rate"),
            "expected_calibration_error": metrics.get("expected_calibration_error"),
        },
    }
    open_set_lane = {
        "claim_type": "unknown rejection gate",
        "claim_ceiling": "source_hint",
        "evidence_kind": "open-set unknown rejection",
        "metric_key": "unknown_false_accept_rate",
        "unknown_false_accept_rate": metrics.get("unknown_false_accept_rate"),
        "false_attribution_rate": metrics.get("false_attribution_rate"),
        "gate_passed": open_set_passed,
    }
    return {
        "version": SOURCE_EVIDENCE_LANES_VERSION,
        "canonical_lane_order": list(CANONICAL_SOURCE_LANE_ORDER),
        "metadata_provenance_source": metadata_lane,
        "closed_set_pixel_source": closed_set_lane,
        "retrieval_fingerprint_gallery": {
            "claim_type": "nearest-neighbor fingerprint support",
            "claim_ceiling": "source_hint",
            "evidence_kind": "retrieval/fingerprint gallery",
            "requires_hash_bound_gallery": True,
            "allowed_as_standalone_exact_generator_claim": False,
            "limitation": "Nearest prototypes can support a source hint but cannot prove an exact generator without held-out/open-set gates.",
        },
        "source_hint": {
            "claim_type": "operator-facing source hint",
            "claim_ceiling": "source_hint",
            "evidence_kind": "combined weak source hints",
            "exact_generator_names_default": "disabled",
            "allowed_when_gate_fails": True,
        },
        "metadata_provenance_hint": metadata_lane,
        "closed_set_generator_family": closed_set_lane,
        "open_set_unknown_rejection": {
            **open_set_lane,
        },
    }


def _macro_f1(confusion: dict[str, dict[str, int]]) -> float | None:
    labels = sorted(confusion)
    if not labels:
        return None
    scores: list[float] = []
    for label in labels:
        true_positive = confusion.get(label, {}).get(label, 0)
        false_negative = sum(count for predicted, count in confusion.get(label, {}).items() if predicted != label)
        false_positive = sum(row.get(label, 0) for expected, row in confusion.items() if expected != label)
        precision = true_positive / max(1, true_positive + false_positive)
        recall = true_positive / max(1, true_positive + false_negative)
        if precision + recall == 0:
            scores.append(0.0)
        else:
            scores.append(2.0 * precision * recall / (precision + recall))
    return sum(scores) / len(scores)


def metric_value(payload: JsonObject, key: str) -> float | None:
    value = object_value(payload).get(key)
    if value is None:
        return None
    return float_value(value)
