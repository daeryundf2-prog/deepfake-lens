from __future__ import annotations

import json
from pathlib import Path

from .detector_candidate_data import DETECTOR_REGISTRY
from .detector_candidate_listing import _candidate
from .detector_candidate_types import DetectorCandidate
from .json_types import int_value
from .model_registry_audio_support import required_audio_adapter_evidence as _required_audio_adapter_evidence
from .model_runtime_common import _asset_inventory_for_candidate, _checkpoint_for
from .model_runtime_presets import RUNTIME_PRESETS


def build_zero_shot_benchmark_plan(
    root: Path | str,
    *,
    keys: list[str] | None = None,
    checkpoint_dir: Path | str | None = None,
    artifact_root: Path | str = Path("artifacts/zero-shot"),
) -> dict[str, object]:
    selected = [_candidate(key) for key in keys] if keys else list(DETECTOR_REGISTRY)
    artifact_path = Path(artifact_root)
    rows = []
    commands = []
    for candidate in selected:
        preset = RUNTIME_PRESETS.get(candidate.key, {})
        checkpoint = _checkpoint_for(candidate.key, checkpoint_dir) if preset else None
        checkpoint_text = str(checkpoint) if checkpoint else ""
        checkpoint_present = bool(checkpoint and checkpoint.exists())
        runtime = str(preset.get("native_runtime") or "watchlist")
        is_audio = "audio" in candidate.media or "audio" in candidate.task
        profile = artifact_path / (f"{candidate.key}-zero-shot-audio-profile.json" if is_audio else f"{candidate.key}-zero-shot-profile.json")
        benchmark = artifact_path / f"{candidate.key}-zero-shot-benchmark.json"
        profile_status = _zero_shot_status(candidate, checkpoint, preset)
        row_commands: list[str] = []
        if preset:
            runtime_arg = f" --runtime {runtime}" if runtime else ""
            allow_arg = " --allow-external-command" if runtime == "external-command" else ""
            if is_audio:
                row_commands = [
                    f"python -m deepfake_lens models --candidate {candidate.key} --checkpoint {checkpoint_text}{runtime_arg}{allow_arg} --audio-profile-out {profile}",
                    f"python -m deepfake_lens audio {Path(root)} --model-path {profile} --out {artifact_path / (candidate.key + '-zero-shot-audio-report.json')}",
                ]
            else:
                row_commands = [
                    f"python -m deepfake_lens models --candidate {candidate.key} --checkpoint {checkpoint_text}{runtime_arg}{allow_arg} --profile-out {profile}",
                    f"python -m deepfake_lens models --check-profile {profile} --check-image {Path(root)} --check-out {artifact_path / (candidate.key + '-zero-shot-check.json')}",
                    f"python -m deepfake_lens benchmark {Path(root)} --pixel-modes off,deep --model-path {profile} --json-out {benchmark}",
                ]
            commands.extend(row_commands)
        rows.append(
            {
                "key": candidate.key,
                "name": candidate.name,
                "task": candidate.task,
                "priority": candidate.priority,
                "candidate_status": candidate.status,
                "profile_status": profile_status,
                "runtime": runtime,
                "checkpoint": checkpoint_text,
                "runtime_profile": str(profile) if preset else "",
                "media": list(candidate.media),
                "zero_shot_fit": candidate.task in {"zero-shot-image-detector", "source-attribution-detector"} or "zero-shot" in candidate.notes[0].lower(),
                "speed_class": _speed_class(runtime, int_value(preset.get("input_size"))),
                "license_status": "must_review_upstream_terms",
                "source_url": candidate.source_url,
                "asset_inventory": [
                    _asset_inventory_for_candidate(
                        candidate,
                        runtime,
                        checkpoint if checkpoint else Path(""),
                        install_mode="dry-run-only" if not preset else None,
                    )
                ],
                "readiness": {
                    "executable_profile": bool(preset),
                    "checkpoint_present": checkpoint_present,
                    "fail_closed": True,
                    "required_evidence": (
                        _required_audio_adapter_evidence(candidate, runtime)
                        if is_audio and preset
                        else _required_adapter_evidence(candidate, runtime)
                        if preset
                        else ["official paper/code/checkpoint/license must be verified before execution"]
                    ),
                },
                "commands": row_commands,
            }
        )
    return {
        "version": "external-detector-zero-shot-plan-v1",
        "root": str(Path(root)),
        "artifact_root": str(artifact_path),
        "count": len(rows),
        "executable_profile_count": sum(1 for row in rows if row["readiness"]["executable_profile"]),
        "checkpoint_present_count": sum(1 for row in rows if row["readiness"]["checkpoint_present"]),
        "rows": rows,
        "commands": commands,
        "claim_gate": [
            "Run models --check-profile for every executable profile.",
            "Record upstream license and checkpoint terms before using results in reports.",
            "Use held-out benchmark manifests; zero-shot rows are not training evidence.",
            "Keep watchlist candidates in planning status until official code/checkpoint/license are verified.",
        ],
    }


def write_zero_shot_benchmark_plan(
    path: Path | str,
    root: Path | str,
    *,
    keys: list[str] | None = None,
    checkpoint_dir: Path | str | None = None,
    artifact_root: Path | str = Path("artifacts/zero-shot"),
) -> dict[str, object]:
    payload = build_zero_shot_benchmark_plan(root, keys=keys, checkpoint_dir=checkpoint_dir, artifact_root=artifact_root)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _runtime_profile_readiness(candidate: DetectorCandidate, runtime: str, checkpoint_path: Path) -> dict[str, object]:
    return {
        "status": "scaffold_only",
        "fail_closed": True,
        "candidate_key": candidate.key,
        "runtime": runtime,
        "checkpoint_path": str(checkpoint_path),
        "required_evidence": _required_adapter_evidence(candidate, runtime),
        "fail_closed_checks": _fail_closed_checks(candidate, runtime),
        "claim_policy": "Do not use this profile for source or AI-generation claims until required_evidence is complete and a held-out benchmark is recorded.",
    }


def _required_adapter_evidence(candidate: DetectorCandidate, runtime: str) -> list[str]:
    evidence = [
        f"official source URL reviewed: {candidate.source_url}",
        "upstream license and checkpoint redistribution terms recorded",
        "local checkpoint or official command path recorded",
        "checkpoint SHA-256 recorded when a checkpoint is used",
        "models --check-profile result saved",
        "held-out benchmark JSON saved with non-empty samples",
        "calibration report saved for the intended dataset",
    ]
    if runtime in {"external-command", "command"}:
        evidence.append("allow_external_command remains false unless the local command and repo are trusted")
    if runtime in {"fsd", "forensic-self-descriptions"}:
        evidence.append("optional FSD package import and API shape verified locally")
    if runtime in {"huggingface-image-classification", "hf-image-classification", "transformers-image-classification"}:
        evidence.extend(
            [
                "transformers and torch import verified in the local environment",
                "Hugging Face model is cached locally or provided as a local model directory",
                "local_files_only=true confirmed during scan/eval",
                "positive/negative label mapping verified against the model card and profile-check output",
            ]
        )
    if candidate.key == "nonescape-2026":
        evidence.append("Nonescape ONNX/safetensors input shape, output score index, and mini/full model choice verified")
    if candidate.key == "ai-source-detector-onnx":
        evidence.append("ONNX output labels, AI-positive indices, real-negative index, and quantized/full checkpoint choice verified")
    if candidate.key == "dda-neurips-2025":
        evidence.append("DDA checkpoint release, 14-benchmark setting, and repo inference command verified")
    if candidate.key in {"lida-cvpr-2026", "fsd-cvpr-2025"}:
        evidence.append("source attribution gallery, open-set rejection, and source_scores mapping verified")
    if candidate.key == "d3qe-iccv-2025":
        evidence.append("autoregressive generator subset and ARForensics-style labels verified before using specialist scores")
    if candidate.key in {"clide-wacv-2026", "dual-path-2026"}:
        evidence.append("zero-shot or patch/localization outputs are mapped into Deepfake Lens score/source fields")
    return evidence


def _fail_closed_checks(candidate: DetectorCandidate, runtime: str) -> list[str]:
    checks = [
        "missing or unreadable checkpoint returns available=false",
        "unsupported optional runtime returns available=false",
        "profile validation writes detail and limitations instead of a guessed score",
    ]
    if runtime in {"external-command", "command"}:
        checks.insert(0, "allow_external_command=false blocks execution by default")
    if runtime in {"fsd", "forensic-self-descriptions"}:
        checks.append("missing FSD package returns available=false")
    if runtime in {"huggingface-image-classification", "hf-image-classification", "transformers-image-classification"}:
        checks.extend(
            [
                "missing transformers/torch returns available=false",
                "uncached Hugging Face model with local_files_only=true returns available=false",
                "unrecognized class labels return available=false instead of a guessed score",
            ]
        )
    if "source-attribution" in candidate.task:
        checks.append("source_scores are only emitted when attribution runtime succeeds")
    if candidate.key == "nonescape-2026":
        checks.append("missing ONNX Runtime, torch/safetensors, or unresolved Nonescape checkpoint returns available=false")
    if candidate.key == "ai-source-detector-onnx":
        checks.append("missing ONNX Runtime/checkpoint returns available=false and multi-class output labels are not guessed")
    return checks


def _zero_shot_status(candidate: DetectorCandidate, checkpoint: Path | None, preset: dict[str, object]) -> str:
    if preset and checkpoint and checkpoint.exists():
        return "executable_checkpoint_present"
    if preset:
        return "executable_profile_scaffold"
    if candidate.status == "watchlist":
        return "watchlist_only"
    return "research_reference"


def _speed_class(runtime: str, input_size: int) -> str:
    if runtime in {"fsd", "forensic-self-descriptions"}:
        return "medium_optional_python"
    if runtime in {"huggingface-image-classification", "hf-image-classification", "transformers-image-classification"}:
        return "medium_optional_hf"
    if runtime in {"hf-audio-classification", "huggingface-audio-classification", "transformers-audio-classification"}:
        return "medium_optional_audio_hf"
    if runtime == "external-command":
        return "unknown_external_command"
    if input_size and input_size <= 224:
        return "fast_profile_target"
    if input_size:
        return "medium_profile_target"
    return "unknown"
