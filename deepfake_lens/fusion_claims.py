from __future__ import annotations

from collections.abc import Mapping, Sequence


def build_fusion_claim_policy(
    *,
    metrics: Mapping[str, object],
    target_false_positive_rate: float,
    manual_review: Mapping[str, object],
) -> dict[str, object]:
    blockers: list[str] = []
    fpr = _float_metric(metrics.get("false_positive_rate"), default=1.0)
    if fpr > target_false_positive_rate:
        blockers.append("fpr_target_violation")
    if bool(manual_review.get("required")):
        blockers.extend(f"manual_review:{reason}" for reason in _string_rows(manual_review.get("reasons")))
    allowed = not blockers
    return {
        "version": "fusion-claim-policy-v1",
        "raise_claim_strength_allowed": allowed,
        "claim_ceiling": "L3" if allowed else "L2",
        "target_false_positive_rate": target_false_positive_rate,
        "observed_false_positive_rate": fpr,
        "observed_recall": _float_metric(metrics.get("recall"), default=0.0),
        "blockers": blockers,
        "rule": "Fusion may raise claim strength only when recall gain stays within the target false-positive-rate budget and no conformal abstention is required.",
    }


def _float_metric(value: object, *, default: float) -> float:
    if isinstance(value, bool):
        return default
    if isinstance(value, int | float):
        return float(value)
    return default


def _string_rows(value: object) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, str):
        return []
    return [str(item) for item in value if isinstance(item, str)]
