from __future__ import annotations

from .detector_candidate_types import DetectorCandidate
from .model_runtime_presets import RUNTIME_PRESETS


def _candidate_profile_availability(candidate: DetectorCandidate) -> tuple[str, str, str]:
    license_status = _license_status_for_candidate(candidate)
    if candidate.status == "watchlist":
        return "unsupported", "watchlist entry; no local adapter contract is ready", "unsupported"
    if candidate.status == "reference":
        return "sample-only", "reference benchmark or framework, not a directly executable local profile", "sample-only"
    if candidate.status == "research":
        return "sample-only", "research candidate requires local repository, weights, license review, and held-out validation", "sample-only"
    if license_status in {"non-commercial", "must_review_upstream_terms"}:
        return "gated", f"license status is {license_status}; record terms and checksum before enabling", "L2 benchmark comparison only"
    if candidate.adapter_target in {"onnx profile", "huggingface-image-classification profile", "hf-audio-classification profile"}:
        return "available", "adapter scaffold is known, but local checkpoint/profile validation is still required", "L2 model-score-only"
    return "gated", "candidate profile needs local checkpoint or trusted command plus validation before claims", "L2 benchmark comparison only"


def _license_status_for_candidate(candidate: DetectorCandidate) -> str:
    notes = " ".join(candidate.notes).lower()
    if "non-commercial" in notes or "cc-by-nc" in notes:
        return "non-commercial"
    if "apache-2.0" in notes or "apache 2.0" in notes:
        return "Apache-2.0"
    if "mit" in notes:
        return "MIT"
    return "must_review_upstream_terms"


def _commercial_use_status_for_candidate(candidate: DetectorCandidate) -> str:
    notes = " ".join(candidate.notes).lower()
    if "non-commercial" in notes or "cc-by-nc" in notes:
        return "not_allowed"
    return "needs_review"


def _dependency_status_for_candidate(candidate: DetectorCandidate) -> str:
    runtime = str(RUNTIME_PRESETS.get(candidate.key, {}).get("native_runtime") or "")
    if runtime:
        return _dependency_status_for_runtime(runtime)
    target = candidate.adapter_target.lower()
    if "onnx" in target:
        return _dependency_status_for_runtime("onnx")
    if "huggingface-image-classification" in target:
        return _dependency_status_for_runtime("huggingface-image-classification")
    if "external-command" in target:
        return _dependency_status_for_runtime("external-command")
    return "manual review required; no executable local dependency contract is registered"


def _dependency_status_for_runtime(runtime: str) -> str:
    normalized = runtime.lower()
    if normalized in {"onnx", "torchscript"}:
        return "requires optional local runtime plus user-provided checkpoint"
    if normalized in {"huggingface-image-classification", "hf-image-classification", "transformers-image-classification"}:
        return "requires transformers, torch, Pillow, and a local cached checkpoint or model directory"
    if normalized in {"external-command", "command"}:
        return "requires trusted local command, local repository, and explicit allow_external_command"
    if normalized in {"fsd", "forensic-self-descriptions"}:
        return "requires optional Forensic Self-Descriptions package/API"
    if normalized in {"hf-audio-classification", "huggingface-audio-classification", "transformers-audio-classification"}:
        return "requires transformers, torch/audio backend, and a local cached audio model"
    return "unsupported runtime until dependency contract is registered"


def _runtime_claim_ceiling(candidate: DetectorCandidate, runtime: str) -> str:
    license_status = _license_status_for_candidate(candidate)
    if candidate.status in {"reference", "research", "watchlist"}:
        return "sample-only"
    if license_status in {"non-commercial", "must_review_upstream_terms"}:
        return "L2 benchmark comparison only"
    if runtime in {
        "onnx",
        "torchscript",
        "huggingface-image-classification",
        "hf-image-classification",
        "transformers-image-classification",
    }:
        return "L2 benchmark comparison only"
    return "L2 benchmark comparison only"


def _redistribution_status_for_candidate(candidate: DetectorCandidate) -> str:
    if candidate.status in {"reference", "watchlist"}:
        return "unknown"
    return "needs_review"
