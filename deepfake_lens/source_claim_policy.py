from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from .json_types import object_list
from .source_w7 import W7_SOURCE_HINT_WORDING


SOURCE_CLAIM_CONTRACT_VERSION: Final = "source-claim-contract-v1"
SOURCE_HINT_ONLY_WORDING: Final = (
    "source_hint_only: metadata, sidecars, provenance text, and uncalibrated source model output "
    "are context hints, not exact generator proof."
)
SOURCE_ATTRIBUTION_WORDING: Final = (
    "source_attribution: exact generator names may be described only as calibrated closed-set "
    "model estimates within the documented held-out evaluation scope."
)
SOURCE_CLAIM_DISTINCTIONS: Final = (
    "verified provenance",
    "metadata hint",
    "source hint",
    "source attribution",
)


@dataclass(frozen=True, slots=True)
class SourceClaimThresholds:
    min_samples: int
    min_top1_accuracy: float
    min_classified_rate: float
    max_false_attribution_rate: float
    max_expected_calibration_error: float


def source_attribution_policy_ready(
    source_eval: Mapping[str, object],
    model_card: Mapping[str, object],
    thresholds: SourceClaimThresholds,
) -> bool:
    return (
        bool(model_card.get("model_ready"))
        and bool(source_eval.get("available"))
        and not bool(source_eval.get("resubstitution", True))
        and bool(source_eval.get("w7_source_attribution_allowed", False))
        and bool(source_eval.get("w7_exact_generator_naming_allowed", False))
        and not source_eval_quality_reasons(source_eval, thresholds)
    )


def build_source_claim_contract(
    source_eval: Mapping[str, object],
    model_card: Mapping[str, object],
    thresholds: SourceClaimThresholds,
) -> dict[str, object]:
    blockers: list[str] = []
    if not bool(model_card.get("model_ready")):
        blockers.append("model_card_not_ready")
    if not bool(source_eval.get("available")):
        blockers.append("source_eval_missing")
    if bool(source_eval.get("resubstitution", True)):
        blockers.append("source_eval_resubstitution")
    blockers.extend(source_eval_quality_reasons(source_eval, thresholds))
    ready = not blockers
    wording = SOURCE_ATTRIBUTION_WORDING if ready else W7_SOURCE_HINT_WORDING
    return {
        "version": SOURCE_CLAIM_CONTRACT_VERSION,
        "wording_mode": "source_attribution" if ready else "source_hint_only",
        "claim_ceiling": "source_attribution" if ready else "source_hint",
        "source_attribution_allowed": ready,
        "exact_generator_claim_allowed": ready,
        "wording": wording,
        "distinctions": list(SOURCE_CLAIM_DISTINCTIONS),
        "required_evidence": [
            "ready model/data card",
            "non-overlapping held-out source evaluation",
            "explicit open_set_gate.passed=true",
            "robustness_transform_report.available=true and passed=true",
            "source_claim_policy.allowed=true",
        ],
        "blockers": _dedupe(blockers),
    }


def source_eval_quality_reasons(source_eval: Mapping[str, object], thresholds: SourceClaimThresholds) -> list[str]:
    if not source_eval.get("available"):
        return []
    reasons: list[str] = []
    _append_gate_reasons(
        reasons,
        source_eval,
        available_key="w7_source_attribution_gate_available",
        passed_key="w7_exact_generator_naming_allowed",
        blocker_key="w7_source_attribution_gate_blockers",
        label="w7_source_attribution_gate",
    )
    _append_gate_reasons(
        reasons,
        source_eval,
        available_key="heldout_claim_gate_available",
        passed_key="heldout_claim_gate_passed",
        blocker_key="heldout_claim_gate_blockers",
        label="heldout_claim_gate",
    )
    _append_gate_reasons(
        reasons,
        source_eval,
        available_key="open_set_gate_available",
        passed_key="open_set_gate_passed",
        blocker_key="open_set_gate_blockers",
        label="open_set_gate",
    )
    _append_gate_reasons(
        reasons,
        source_eval,
        available_key="robustness_transform_report_available",
        passed_key="robustness_transform_report_passed",
        blocker_key="robustness_transform_report_blockers",
        label="robustness_transform_report",
    )
    _append_gate_reasons(
        reasons,
        source_eval,
        available_key="source_claim_policy_available",
        passed_key="source_claim_policy_allowed",
        blocker_key="source_claim_policy_blockers",
        label="source_claim_policy",
    )
    samples = _int_value(source_eval.get("samples"))
    if samples < thresholds.min_samples:
        reasons.append(f"source-eval samples<{thresholds.min_samples}")
    top1_accuracy = _optional_float(source_eval.get("top1_accuracy"))
    if top1_accuracy is None:
        reasons.append("source-eval top1_accuracy is missing")
    elif top1_accuracy < thresholds.min_top1_accuracy:
        reasons.append(f"source-eval top1_accuracy<{thresholds.min_top1_accuracy:.2f}")
    classified_rate = _optional_float(source_eval.get("classified_rate"))
    if classified_rate is not None and classified_rate < thresholds.min_classified_rate:
        reasons.append(f"source-eval classified_rate<{thresholds.min_classified_rate:.2f}")
    false_attribution_rate = _optional_float(source_eval.get("open_set_false_attribution_rate"))
    if false_attribution_rate is not None and false_attribution_rate > thresholds.max_false_attribution_rate:
        reasons.append(f"source-eval open_set_false_attribution_rate>{thresholds.max_false_attribution_rate:.2f}")
    calibration_error = _optional_float(source_eval.get("expected_calibration_error"))
    if calibration_error is not None and calibration_error > thresholds.max_expected_calibration_error:
        reasons.append(f"source-eval expected_calibration_error>{thresholds.max_expected_calibration_error:.2f}")
    return _dedupe(reasons)


def _append_gate_reasons(
    reasons: list[str],
    source_eval: Mapping[str, object],
    *,
    available_key: str,
    passed_key: str,
    blocker_key: str,
    label: str,
) -> None:
    if not bool(source_eval.get(available_key, False)):
        reasons.append(f"source-eval {label} is missing")
        return
    if bool(source_eval.get(passed_key, False)):
        return
    blockers = _string_list(source_eval.get(blocker_key))
    if blockers:
        reasons.append(f"source-eval {label} did not pass: {', '.join(blockers[:8])}")
    else:
        reasons.append(f"source-eval {label} did not pass")


def _optional_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str | bytes | int | float):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _int_value(value: object) -> int:
    parsed = _optional_float(value)
    return int(round(parsed)) if parsed is not None else 0


def _string_list(value: object) -> list[str]:
    items = object_list(value)
    if items:
        return [text for item in items if (text := str(item))]
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return []


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            deduped.append(item)
    return deduped
