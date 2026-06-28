from __future__ import annotations

import json
from pathlib import Path

from .datasets import asset_inventory_schema
from .detector_candidate_data import DETECTOR_REGISTRY
from .detector_candidate_listing import _candidate
from .model_runtime_common import _asset_inventory_for_candidate
from .model_runtime_presets import RUNTIME_PRESETS


def build_adapter_plan(candidate_key: str, checkpoint: Path | str | None = None) -> dict[str, object]:
    candidate = _candidate(candidate_key)
    checkpoint_text = str(checkpoint) if checkpoint else "<local-checkpoint>"
    preset = RUNTIME_PRESETS.get(candidate.key, {})
    runtime = str(preset.get("native_runtime") or "auto")
    runtime_arg = f" --runtime {runtime}" if runtime != "auto" else ""
    allow_arg = " --allow-external-command" if runtime == "external-command" else ""
    profile_flag = "--audio-profile-out" if "audio" in candidate.media or "audio" in candidate.task else "--profile-out"
    profile_name = f"{candidate.key}-audio-profile.json" if profile_flag == "--audio-profile-out" else f"{candidate.key}-runtime-profile.json"
    profile_command = (
        "python -m deepfake_lens models "
        f"--candidate {candidate.key} --checkpoint {checkpoint_text}{runtime_arg}{allow_arg} {profile_flag} artifacts/{profile_name}"
    )
    eval_command = (
        f"python -m deepfake_lens audio data/raw --model-path artifacts/{profile_name} --out artifacts/{candidate.key}-audio-report.json"
        if profile_flag == "--audio-profile-out"
        else f"python -m deepfake_lens eval data/raw --pixel deep --model-path artifacts/{profile_name} --json-out artifacts/{candidate.key}-eval.json"
    )
    if profile_flag == "--audio-profile-out":
        validation_commands = [
            profile_command,
            eval_command,
            "python -m deepfake_lens datasets --modality audio --format json",
            f"python -m deepfake_lens report data/raw --model-path artifacts/{profile_name} --out artifacts/{candidate.key}-case.json",
        ]
    else:
        validation_commands = [
            profile_command,
            eval_command,
            f"python -m deepfake_lens benchmark data/raw --pixel-modes off,deep --model-path artifacts/{profile_name} --json-out artifacts/{candidate.key}-benchmark.json --md-out artifacts/{candidate.key}-benchmark.md",
            f"python -m deepfake_lens calibrate data/raw --pixel deep --report-out artifacts/{candidate.key}-calibration-report.json --out artifacts/{candidate.key}-calibration.json",
        ]
    return {
        "version": "detector-adapter-plan-v1",
        "candidate": candidate.to_json(),
        "checkpoint": checkpoint_text,
        "asset_inventory_schema": asset_inventory_schema(),
        "asset_inventory": [_asset_inventory_for_candidate(candidate, runtime, Path(checkpoint_text))],
        "profile_command": profile_command,
        "validation_commands": validation_commands,
        "guardrails": [
            "Do not commit checkpoint files unless the license explicitly allows redistribution.",
            "Record source URL, license, checksum, input size, activation, and score index before trusting scores.",
            "Treat unavailable optional runtimes as fail-closed and keep scan/eval local-only.",
        ],
    }


def write_adapter_plan(path: Path | str, candidate_key: str, checkpoint: Path | str | None = None) -> dict[str, object]:
    payload = build_adapter_plan(candidate_key, checkpoint)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def build_adapter_matrix(keys: list[str] | None = None) -> dict[str, object]:
    selected = [_candidate(key) for key in keys] if keys else [candidate for candidate in DETECTOR_REGISTRY if candidate.status in {"candidate", "research"}]
    return {
        "version": "detector-adapter-matrix-v1",
        "count": len(selected),
        "plans": [build_adapter_plan(candidate.key) for candidate in selected],
    }


def write_adapter_matrix(path: Path | str, keys: list[str] | None = None) -> dict[str, object]:
    payload = build_adapter_matrix(keys)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload
