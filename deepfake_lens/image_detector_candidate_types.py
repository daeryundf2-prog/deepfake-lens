from __future__ import annotations

from dataclasses import dataclass
from typing import Final, TypedDict


L3_MIN_POSITIVE_SAMPLES: Final = 100
L3_MIN_NEGATIVE_SAMPLES: Final = 100
L3_MIN_AUROC: Final = 0.75
L3_MIN_AVERAGE_PRECISION: Final = 0.75
L4_MIN_POSITIVE_SAMPLES: Final = 500
L4_MIN_NEGATIVE_SAMPLES: Final = 500
L4_MIN_AUROC: Final = 0.90
L4_MIN_AVERAGE_PRECISION: Final = 0.90
L4_MAX_FALSE_POSITIVE_RATE: Final = 0.05
L4_MAX_FALSE_NEGATIVE_RATE: Final = 0.20
L4_MAX_EXPECTED_CALIBRATION_ERROR: Final = 0.05


class ImageCandidateGate(TypedDict, total=False):
    positive_samples: int
    negative_samples: int
    auroc: float
    average_precision: float
    requires_fpr_fnr: bool
    max_false_positive_rate: float
    max_false_negative_rate: float
    max_expected_calibration_error: float


class ImageCandidateMetadata(TypedDict, total=False):
    runtime: str
    access: str
    license_status: str
    limitations: list[str]
    claim_ceiling: str
    claimable_without_heldout_metrics: bool
    minimum_l3_gate: ImageCandidateGate
    minimum_l4_gate: ImageCandidateGate


@dataclass(frozen=True, slots=True)
class ImageDetectorCandidateSpec:
    key: str
    name: str
    task: str
    adapter_target: str
    status: str
    priority: str
    source_url: str
    license_status: str
    runtime: str
    access: str
    dependency_status: str
    claim_ceiling: str
    limitations: tuple[str, ...]
    notes: tuple[str, ...]

    def registry_notes(self) -> list[str]:
        return [
            *self.notes,
            f"license={self.license_status}; runtime={self.runtime}; access={self.access}",
            f"claim_ceiling={self.claim_ceiling}; no L3/L4 claim without local held-out gates.",
        ]

    def to_candidate_metadata(self) -> ImageCandidateMetadata:
        return {
            "runtime": self.runtime,
            "access": self.access,
            "license_status": self.license_status,
            "limitations": list(self.limitations),
            "claim_ceiling": self.claim_ceiling,
            "claimable_without_heldout_metrics": False,
            "minimum_l3_gate": {
                "positive_samples": L3_MIN_POSITIVE_SAMPLES,
                "negative_samples": L3_MIN_NEGATIVE_SAMPLES,
                "auroc": L3_MIN_AUROC,
                "average_precision": L3_MIN_AVERAGE_PRECISION,
                "requires_fpr_fnr": True,
            },
            "minimum_l4_gate": {
                "positive_samples": L4_MIN_POSITIVE_SAMPLES,
                "negative_samples": L4_MIN_NEGATIVE_SAMPLES,
                "auroc": L4_MIN_AUROC,
                "average_precision": L4_MIN_AVERAGE_PRECISION,
                "max_false_positive_rate": L4_MAX_FALSE_POSITIVE_RATE,
                "max_false_negative_rate": L4_MAX_FALSE_NEGATIVE_RATE,
                "max_expected_calibration_error": L4_MAX_EXPECTED_CALIBRATION_ERROR,
            },
        }
