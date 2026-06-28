from __future__ import annotations

import json
from pathlib import Path

from .detector_candidate_data import DETECTOR_REGISTRY
from .detector_candidate_types import DetectorCandidate


def list_detector_candidates(*, focus: str | None = None, media: str | None = None) -> dict[str, object]:
    candidates = DETECTOR_REGISTRY
    if media:
        wanted = media.lower()
        candidates = [candidate for candidate in candidates if wanted in candidate.media]
    if focus:
        needle = focus.lower()
        if needle in {"benchmark", "benchmarks"}:
            candidates = [candidate for candidate in candidates if _is_benchmark_candidate(candidate)]
        else:
            candidates = [
                candidate
                for candidate in candidates
                if needle in candidate.task.lower()
                or needle in candidate.adapter_target.lower()
                or needle in candidate.name.lower()
                or needle in candidate.key.lower()
                or any(needle in item.lower() for item in candidate.media)
            ]
    return {
        "version": "detector-registry-v1",
        "count": len(candidates),
        "filters": {"focus": focus, "media": media},
        "candidates": [candidate.to_json() for candidate in candidates],
    }


def write_detector_registry(path: Path | str, *, focus: str | None = None, media: str | None = None) -> dict[str, object]:
    payload = list_detector_candidates(focus=focus, media=media)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _candidate(candidate_key: str) -> DetectorCandidate:
    for candidate in DETECTOR_REGISTRY:
        if candidate.key == candidate_key:
            return candidate
    raise ValueError(f"unknown detector candidate: {candidate_key}")


def _is_benchmark_candidate(candidate: DetectorCandidate) -> bool:
    return (
        candidate.task == "benchmark"
        or "benchmark" in candidate.task.lower()
        or "benchmark" in candidate.adapter_target.lower()
        or "benchmark" in candidate.media
        or candidate.adapter_target in {"onnx profile", "huggingface-image-classification profile"}
        or candidate.adapter_target.startswith("trusted external-command")
    )
