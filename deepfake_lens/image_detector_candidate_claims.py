from __future__ import annotations

from typing import TypeAlias, TypedDict

from .image_detector_candidate_types import (
    L3_MIN_AUROC,
    L3_MIN_AVERAGE_PRECISION,
    L3_MIN_NEGATIVE_SAMPLES,
    L3_MIN_POSITIVE_SAMPLES,
    L4_MAX_EXPECTED_CALIBRATION_ERROR,
    L4_MAX_FALSE_NEGATIVE_RATE,
    L4_MAX_FALSE_POSITIVE_RATE,
    L4_MIN_AUROC,
    L4_MIN_AVERAGE_PRECISION,
    L4_MIN_NEGATIVE_SAMPLES,
    L4_MIN_POSITIVE_SAMPLES,
)


ImageMetricValue: TypeAlias = int | float | None


class ImageClaimMetricGates(TypedDict, total=False):
    min_auroc: float
    min_average_precision: float
    requires_false_positive_rate: bool
    requires_false_negative_rate: bool
    requires_expected_calibration_error: bool
    max_false_positive_rate: float
    max_false_negative_rate: float
    max_expected_calibration_error: float


class ImageClaimSampleEligibility(TypedDict):
    positive_count: int
    negative_count: int
    minimum_positive_count: int
    minimum_negative_count: int
    eligible: bool


class ImageClaimBoundarySection(TypedDict):
    status: str
    blockers: list[str]
    sample_count_eligibility: ImageClaimSampleEligibility
    metric_gates: ImageClaimMetricGates


class ImageClaimEvidenceBoundaries(TypedDict):
    version: str
    positive_count: int
    negative_count: int
    l3_status: str
    l4_status: str
    blocked_reasons: list[str]
    l3: ImageClaimBoundarySection
    l4: ImageClaimBoundarySection
    claim_level: str


def image_claim_evidence_boundaries(
    positive_count: int,
    negative_count: int,
    *,
    auroc: ImageMetricValue,
    average_precision: ImageMetricValue,
    false_positive_rate: ImageMetricValue,
    false_negative_rate: ImageMetricValue,
    expected_calibration_error: ImageMetricValue,
) -> ImageClaimEvidenceBoundaries:
    l3_reasons = _l3_blocked_reasons(
        positive_count,
        negative_count,
        auroc=auroc,
        average_precision=average_precision,
        false_positive_rate=false_positive_rate,
        false_negative_rate=false_negative_rate,
        expected_calibration_error=expected_calibration_error,
    )
    l4_reasons = _l4_blocked_reasons(
        positive_count,
        negative_count,
        auroc=auroc,
        average_precision=average_precision,
        false_positive_rate=false_positive_rate,
        false_negative_rate=false_negative_rate,
        expected_calibration_error=expected_calibration_error,
    )
    l3_status = "blocked" if l3_reasons else "eligible_for_review"
    l4_status = "blocked" if l4_reasons else "eligible_for_review"
    return {
        "version": "w3-image-claim-evidence-boundaries-v1",
        "positive_count": positive_count,
        "negative_count": negative_count,
        "l3_status": l3_status,
        "l4_status": l4_status,
        "blocked_reasons": l3_reasons,
        "l3": _boundary_section(
            status=l3_status,
            blockers=l3_reasons,
            positive_count=positive_count,
            negative_count=negative_count,
            positive_minimum=L3_MIN_POSITIVE_SAMPLES,
            negative_minimum=L3_MIN_NEGATIVE_SAMPLES,
            metric_gates={
                "min_auroc": L3_MIN_AUROC,
                "min_average_precision": L3_MIN_AVERAGE_PRECISION,
                "requires_false_positive_rate": True,
                "requires_false_negative_rate": True,
                "requires_expected_calibration_error": True,
            },
        ),
        "l4": _boundary_section(
            status=l4_status,
            blockers=l4_reasons,
            positive_count=positive_count,
            negative_count=negative_count,
            positive_minimum=L4_MIN_POSITIVE_SAMPLES,
            negative_minimum=L4_MIN_NEGATIVE_SAMPLES,
            metric_gates={
                "min_auroc": L4_MIN_AUROC,
                "min_average_precision": L4_MIN_AVERAGE_PRECISION,
                "max_false_positive_rate": L4_MAX_FALSE_POSITIVE_RATE,
                "max_false_negative_rate": L4_MAX_FALSE_NEGATIVE_RATE,
                "max_expected_calibration_error": L4_MAX_EXPECTED_CALIBRATION_ERROR,
            },
        ),
        "claim_level": _claim_level(l3_reasons, l4_reasons),
    }


def _l3_blocked_reasons(
    positive_count: int,
    negative_count: int,
    *,
    auroc: ImageMetricValue,
    average_precision: ImageMetricValue,
    false_positive_rate: ImageMetricValue,
    false_negative_rate: ImageMetricValue,
    expected_calibration_error: ImageMetricValue,
) -> list[str]:
    reasons: list[str] = []
    if positive_count < L3_MIN_POSITIVE_SAMPLES:
        reasons.append("heldout_positive_count_below_100")
    if negative_count < L3_MIN_NEGATIVE_SAMPLES:
        reasons.append("heldout_negative_count_below_100")
    if not isinstance(auroc, int | float):
        reasons.append("auroc_missing")
    elif float(auroc) < L3_MIN_AUROC:
        reasons.append("auroc_below_0_75")
    if not isinstance(average_precision, int | float):
        reasons.append("average_precision_missing")
    elif float(average_precision) < L3_MIN_AVERAGE_PRECISION:
        reasons.append("average_precision_below_0_75")
    if not isinstance(false_positive_rate, int | float):
        reasons.append("false_positive_rate_missing")
    if not isinstance(false_negative_rate, int | float):
        reasons.append("false_negative_rate_missing")
    if not isinstance(expected_calibration_error, int | float):
        reasons.append("expected_calibration_error_missing")
    return reasons


def _l4_blocked_reasons(
    positive_count: int,
    negative_count: int,
    *,
    auroc: ImageMetricValue,
    average_precision: ImageMetricValue,
    false_positive_rate: ImageMetricValue,
    false_negative_rate: ImageMetricValue,
    expected_calibration_error: ImageMetricValue,
) -> list[str]:
    reasons: list[str] = []
    if positive_count < L4_MIN_POSITIVE_SAMPLES:
        reasons.append("heldout_positive_count_below_500")
    if negative_count < L4_MIN_NEGATIVE_SAMPLES:
        reasons.append("heldout_negative_count_below_500")
    if not isinstance(auroc, int | float):
        reasons.append("auroc_missing")
    elif float(auroc) < L4_MIN_AUROC:
        reasons.append("auroc_below_0_90")
    if not isinstance(average_precision, int | float):
        reasons.append("average_precision_missing")
    elif float(average_precision) < L4_MIN_AVERAGE_PRECISION:
        reasons.append("average_precision_below_0_90")
    if not isinstance(false_positive_rate, int | float):
        reasons.append("false_positive_rate_missing")
    elif float(false_positive_rate) > L4_MAX_FALSE_POSITIVE_RATE:
        reasons.append("false_positive_rate_above_0_05")
    if not isinstance(false_negative_rate, int | float):
        reasons.append("false_negative_rate_missing")
    elif float(false_negative_rate) > L4_MAX_FALSE_NEGATIVE_RATE:
        reasons.append("false_negative_rate_above_0_20")
    if not isinstance(expected_calibration_error, int | float):
        reasons.append("expected_calibration_error_missing")
    elif float(expected_calibration_error) > L4_MAX_EXPECTED_CALIBRATION_ERROR:
        reasons.append("expected_calibration_error_above_0_05")
    return reasons


def _boundary_section(
    *,
    status: str,
    blockers: list[str],
    positive_count: int,
    negative_count: int,
    positive_minimum: int,
    negative_minimum: int,
    metric_gates: ImageClaimMetricGates,
) -> ImageClaimBoundarySection:
    return {
        "status": status,
        "blockers": blockers,
        "sample_count_eligibility": {
            "positive_count": positive_count,
            "negative_count": negative_count,
            "minimum_positive_count": positive_minimum,
            "minimum_negative_count": negative_minimum,
            "eligible": positive_count >= positive_minimum and negative_count >= negative_minimum,
        },
        "metric_gates": metric_gates,
    }


def _claim_level(l3_reasons: list[str], l4_reasons: list[str]) -> str:
    if not l4_reasons:
        return "l4-evidence-present-review-required"
    if not l3_reasons:
        return "l3-evidence-present-review-required"
    return "sample-only"
