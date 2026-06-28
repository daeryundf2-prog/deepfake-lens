from __future__ import annotations

import json
from pathlib import Path

from .detector_candidate_data import DETECTOR_REGISTRY
from .detector_candidate_listing import _candidate
from .model_adapter_plans import build_adapter_plan
from .model_registry_audio_support import audio_fail_closed_checks as _audio_fail_closed_checks
from .model_registry_audio_support import required_audio_adapter_evidence as _required_audio_adapter_evidence
from .model_runtime_common import _checkpoint_for
from .model_runtime_presets import RUNTIME_PRESETS
from .model_zero_shot_profiles import _fail_closed_checks, _required_adapter_evidence


def build_adapter_validation_suite(
    root: Path | str,
    *,
    keys: list[str] | None = None,
    checkpoint_dir: Path | str | None = None,
) -> dict[str, object]:
    selected = [_candidate(key) for key in keys] if keys else [candidate for candidate in DETECTOR_REGISTRY if candidate.key in RUNTIME_PRESETS]
    artifacts = Path("artifacts")
    rows = []
    commands = []
    for candidate in selected:
        checkpoint = _checkpoint_for(candidate.key, checkpoint_dir)
        is_audio = "audio" in candidate.media or "audio" in candidate.task
        profile = artifacts / (f"{candidate.key}-audio-profile.json" if is_audio else f"{candidate.key}-runtime-profile.json")
        plan = build_adapter_plan(candidate.key, checkpoint)
        preset = RUNTIME_PRESETS.get(candidate.key, {})
        runtime = str(preset.get("native_runtime") or ("onnx" if checkpoint.suffix == ".onnx" else "torchscript"))
        runtime_arg = f" --runtime {runtime}" if runtime else ""
        allow_arg = " --allow-external-command" if runtime == "external-command" else ""
        if is_audio:
            validate = [
                f"python -m deepfake_lens models --candidate {candidate.key} --checkpoint {checkpoint}{runtime_arg}{allow_arg} --audio-profile-out {profile}",
                f"python -m deepfake_lens audio {root} --model-path {profile} --out {artifacts / (candidate.key + '-audio-report.json')}",
                "python -m deepfake_lens datasets --modality audio --format json",
            ]
        else:
            validate = [
                f"python -m deepfake_lens models --candidate {candidate.key} --checkpoint {checkpoint}{runtime_arg}{allow_arg} --profile-out {profile}",
                f"python -m deepfake_lens models --check-profile {profile} --check-image {root} --check-out {artifacts / (candidate.key + '-profile-check.json')}",
                f"python -m deepfake_lens eval {root} --pixel deep --model-path {profile} --json-out {artifacts / (candidate.key + '-eval.json')} --localization",
                f"python -m deepfake_lens benchmark {root} --pixel-modes off,deep --model-path {profile} --json-out {artifacts / (candidate.key + '-benchmark.json')} --html-out {artifacts / (candidate.key + '-benchmark.html')}",
            ]
        rows.append(
            {
                "candidate": candidate.to_json(),
                "checkpoint": str(checkpoint),
                "runtime_profile": str(profile),
                "adapter_family": RUNTIME_PRESETS.get(candidate.key, {}).get("adapter_family", "generic"),
                "validation_commands": validate,
                "guardrails": plan["guardrails"],
                "fail_closed_checks": _audio_fail_closed_checks(runtime) if is_audio else _fail_closed_checks(candidate, runtime),
                "required_evidence": _required_audio_adapter_evidence(candidate, runtime) if is_audio else _required_adapter_evidence(candidate, runtime),
            }
        )
        commands.extend(validate)
    return {
        "version": "adapter-validation-suite-v1",
        "root": str(Path(root)),
        "count": len(rows),
        "candidates": rows,
        "commands": commands,
        "acceptance": [
            "Every profile loads fail-closed when optional runtime dependencies are unavailable.",
            "Benchmark JSON records samples, precision, recall, FPR, AUROC when enough labeled samples exist.",
            "Calibration must be regenerated on the target dataset before using scores operationally.",
        ],
    }


def write_adapter_validation_suite(
    path: Path | str,
    root: Path | str,
    *,
    keys: list[str] | None = None,
    checkpoint_dir: Path | str | None = None,
) -> dict[str, object]:
    payload = build_adapter_validation_suite(root, keys=keys, checkpoint_dir=checkpoint_dir)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload
