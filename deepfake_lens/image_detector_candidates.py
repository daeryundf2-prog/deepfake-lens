from __future__ import annotations

from typing import TypedDict

from .image_detector_candidate_claims import image_claim_evidence_boundaries
from .image_detector_candidate_data import W3_EXISTING_IMAGE_CANDIDATE_METADATA, W3_IMAGE_DETECTOR_CANDIDATES
from .image_detector_candidate_types import ImageCandidateMetadata, ImageDetectorCandidateSpec


def w3_candidate_specs() -> tuple[ImageDetectorCandidateSpec, ...]:
    return W3_IMAGE_DETECTOR_CANDIDATES


def w3_candidate_metadata(key: str) -> ImageCandidateMetadata:
    for spec in W3_IMAGE_DETECTOR_CANDIDATES:
        if spec.key == key:
            return spec.to_candidate_metadata()
    metadata = W3_EXISTING_IMAGE_CANDIDATE_METADATA.get(key)
    if metadata is None:
        return {}
    copied: ImageCandidateMetadata = {}
    if "runtime" in metadata:
        copied["runtime"] = metadata["runtime"]
    if "access" in metadata:
        copied["access"] = metadata["access"]
    if "license_status" in metadata:
        copied["license_status"] = metadata["license_status"]
    if "limitations" in metadata:
        copied["limitations"] = list(metadata["limitations"])
    if "claim_ceiling" in metadata:
        copied["claim_ceiling"] = metadata["claim_ceiling"]
    if "claimable_without_heldout_metrics" in metadata:
        copied["claimable_without_heldout_metrics"] = metadata["claimable_without_heldout_metrics"]
    if "minimum_l3_gate" in metadata:
        copied["minimum_l3_gate"] = metadata["minimum_l3_gate"]
    if "minimum_l4_gate" in metadata:
        copied["minimum_l4_gate"] = metadata["minimum_l4_gate"]
    return copied


class ImageCandidateMatrix(TypedDict):
    version: str
    candidate_keys: list[str]
    claim_policy: str
    candidates: dict[str, ImageCandidateMetadata]


def image_candidate_matrix() -> ImageCandidateMatrix:
    keys = [
        "capcheck-ai-image-hf",
        "dima806-ai-vs-real-image-hf",
        "safe-ai-generated-image-detector",
        "aide-iclr-2025",
        "rigid-training-free-image-detector",
    ]
    return {
        "version": "w3-image-detector-candidate-matrix-v1",
        "candidate_keys": keys,
        "claim_policy": "No candidate may promote L3/L4 without real public held-out sample gates and metrics.",
        "candidates": {key: w3_candidate_metadata(key) for key in keys},
    }


__all__ = [
    "ImageDetectorCandidateSpec",
    "image_candidate_matrix",
    "image_claim_evidence_boundaries",
    "w3_candidate_metadata",
    "w3_candidate_specs",
]
