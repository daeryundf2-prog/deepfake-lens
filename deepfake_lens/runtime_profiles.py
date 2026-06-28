from __future__ import annotations

import json
from pathlib import Path


def build_runtime_profiles() -> dict[str, object]:
    profiles = {
        "cpu-light": _profile(
            "cpu-light",
            purpose="Fast local triage for large folders on CPU.",
            pixel="off",
            max_files=500,
            workers=1,
            per_file_timeout_seconds=5.0,
            max_file_bytes=50 * 1024 * 1024,
            model_lanes=["metadata", "lightweight pixel heuristics"],
        ),
        "cpu-full": _profile(
            "cpu-full",
            purpose="Deeper local CPU scan when runtime budget is available.",
            pixel="deep",
            max_files=250,
            workers=2,
            per_file_timeout_seconds=20.0,
            max_file_bytes=250 * 1024 * 1024,
            model_lanes=["pixel ensemble", "metadata", "video/audio bounded windows"],
        ),
        "gpu-optional": _profile(
            "gpu-optional",
            purpose="Optional local GPU-backed profiles with pre-downloaded weights.",
            pixel="deep",
            max_files=250,
            workers=1,
            per_file_timeout_seconds=30.0,
            max_file_bytes=500 * 1024 * 1024,
            model_lanes=["external model profile", "pixel ensemble", "video/audio bounded windows"],
        ),
    }
    return {
        "version": "runtime-profile-tiers-v1",
        "local_only": True,
        "profiles": profiles,
        "download_policy": {
            "user_media_uploads": False,
            "automatic_weight_downloads": False,
            "explicit_model_downloads_required": True,
            "explicit_dataset_downloads_required": True,
        },
    }


def write_runtime_profiles(path: Path | str) -> dict[str, object]:
    payload = build_runtime_profiles()
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _profile(
    key: str,
    *,
    purpose: str,
    pixel: str,
    max_files: int,
    workers: int,
    per_file_timeout_seconds: float,
    max_file_bytes: int,
    model_lanes: list[str],
) -> dict[str, object]:
    return {
        "key": key,
        "purpose": purpose,
        "local_only": True,
        "automatic_weight_downloads": False,
        "explicit_model_downloads_required": True,
        "explicit_dataset_downloads_required": True,
        "scan_defaults": {
            "pixel": pixel,
            "max_files": max_files,
            "workers": workers,
            "checkpoint_every": 25,
            "per_file_timeout_seconds": per_file_timeout_seconds,
            "max_file_bytes": max_file_bytes,
            "audio_max_analysis_seconds": 30.0,
            "allow_symlinks": False,
        },
        "model_lanes": model_lanes,
        "failure_policy": "fail_closed_when_profile_or_local_weights_are_missing",
    }
