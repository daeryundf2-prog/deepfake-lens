from __future__ import annotations

from pathlib import Path

from .datasets import file_fingerprint
from .detector_candidate_policy import _commercial_use_status_for_candidate, _license_status_for_candidate, _redistribution_status_for_candidate
from .detector_candidate_types import DetectorCandidate
from .json_types import int_value


def _infer_runtime(candidate: DetectorCandidate, preset: dict[str, object], checkpoint_path: Path) -> str:
    suffix = checkpoint_path.suffix.lower()
    if candidate.key == "nonescape-2026" and suffix == ".safetensors":
        return "external-command"
    if preset.get("native_runtime"):
        return str(preset["native_runtime"])
    return "onnx" if suffix == ".onnx" else "torchscript"


def _asset_inventory_for_candidate(
    candidate: DetectorCandidate,
    runtime: str,
    checkpoint: Path | None,
    *,
    install_mode: str | None = None,
) -> dict[str, object]:
    local_path = str(checkpoint) if checkpoint and str(checkpoint) != "." else ""
    return {
        "asset_type": "model-checkpoint" if local_path else "model-reference",
        "name": candidate.name,
        "url": candidate.source_url,
        "license": _license_status_for_candidate(candidate),
        "checksum_sha256": file_fingerprint(checkpoint) if checkpoint and checkpoint.is_file() else "",
        "version_or_date": "candidate",
        "citation": candidate.source_url,
        "local_path": local_path,
        "redistribution": _redistribution_status_for_candidate(candidate),
        "install_mode": install_mode or _install_mode_for_runtime(candidate, runtime, bool(local_path)),
        "commercial_use": _commercial_use_status_for_candidate(candidate),
        "runtime": runtime,
        "candidate_key": candidate.key,
    }


def _runtime_profile_contract(
    candidate: DetectorCandidate,
    runtime: str,
    profile: dict[str, object],
    inventory: dict[str, object],
) -> dict[str, object]:
    is_video = "video" in candidate.media or "video" in candidate.task
    required_fields = ["available", "score", "confidence", "detail", "limitations", "failure_code"]
    if is_video:
        required_fields.extend(["sampled_timestamps", "frame_hashes", "sampling_policy"])
    return {
        "candidate_key": candidate.key,
        "install_mode": str(inventory.get("install_mode", "manual-gated")),
        "license_status": str(inventory.get("license", "must_review_upstream_terms")),
        "checksum_requirement": "checkpoint checksum must be recorded before enabling operational claims",
        "input_format": {
            "media": "video" if is_video else "image",
            "supported_extensions": [".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"] if is_video else [".png", ".jpg", ".jpeg", ".webp"],
            "color_space": "RGB frames" if is_video else "RGB",
            "input_size": int_value(profile.get("input_size"), default=224) if runtime not in {"fsd", "forensic-self-descriptions"} else None,
            "runtime": runtime,
            "sampling": {
                "strategy": "bounded_frame_or_clip_sampling",
                "default_sample_every_seconds": 2.0,
                "record_required": True,
            } if is_video else {},
        },
        "output_schema": {
            "score_range": [0, 100],
            "required_fields": required_fields,
            "optional_fields": ["source_attribution", "source_confidence", "source_scores", "source_top_matches", "metadata_anomalies", "top_frames"],
            "positive_class": "ai_generated_video" if is_video else "ai_generated",
            "negative_class": "real_or_camera_original_video" if is_video else "real_or_camera_original",
        },
        "claim_ceiling": "L2 benchmark comparison only until license, checksum, profile-check, calibration, and held-out benchmark evidence are recorded",
        "fail_closed": True,
        "fail_closed_code": "optional_dependency_missing",
    }


def _install_mode_for_runtime(candidate: DetectorCandidate, runtime: str, has_checkpoint: bool) -> str:
    if candidate.status in {"reference", "watchlist"}:
        return "dry-run-only"
    if runtime in {"onnx", "torchscript"}:
        return "user-provided" if has_checkpoint else "manual-gated"
    if runtime in {
        "external-command",
        "command",
        "fsd",
        "forensic-self-descriptions",
        "huggingface-image-classification",
        "hf-image-classification",
        "transformers-image-classification",
        "hf-audio-classification",
        "huggingface-audio-classification",
        "transformers-audio-classification",
    }:
        return "manual-gated"
    return "unsupported"


def _checkpoint_for(candidate_key: str, checkpoint_dir: Path | str | None) -> Path:
    if checkpoint_dir is None:
        return Path("checkpoints") / f"{candidate_key}.onnx"
    directory = Path(checkpoint_dir)
    for suffix in (".onnx", ".pt", ".pth", ".torchscript"):
        candidate = directory / f"{candidate_key}{suffix}"
        if candidate.exists():
            return candidate
    return directory / f"{candidate_key}.onnx"
