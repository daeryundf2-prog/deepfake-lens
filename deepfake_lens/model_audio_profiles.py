from __future__ import annotations

import json
from pathlib import Path

from .datasets import asset_inventory_schema, validate_asset_inventory
from .detector_candidate_data import AUDIO_PROFILE_PACK_CANDIDATES
from .detector_candidate_listing import _candidate
from .json_types import float_value, int_value
from .model_registry_audio_support import audio_runtime_profile_contract as _audio_runtime_profile_contract
from .model_registry_audio_support import audio_runtime_profile_readiness as _audio_runtime_profile_readiness
from .model_runtime_common import _asset_inventory_for_candidate, _checkpoint_for
from .model_runtime_presets import RUNTIME_PRESETS


def build_audio_runtime_profile(
    candidate_key: str,
    checkpoint: Path | str = "",
    *,
    runtime: str | None = None,
    command_template: str | None = None,
    allow_external_command: bool = False,
    timeout_seconds: int = 180,
) -> dict[str, object]:
    candidate = _candidate(candidate_key)
    if "audio" not in candidate.media and "audio" not in candidate.task:
        raise ValueError(f"candidate is not an audio model profile target: {candidate_key}")
    preset = RUNTIME_PRESETS.get(candidate.key, {})
    inferred_runtime = runtime or str(preset.get("native_runtime") or "external-command")
    checkpoint_path = Path(checkpoint) if checkpoint else None
    checkpoint_text = str(checkpoint_path) if checkpoint_path else ""
    payload: dict[str, object] = {
        "type": "deepfake-lens-audio-model-v1",
        "name": candidate.name,
        "candidate_key": candidate.key,
        "adapter_family": preset.get("adapter_family", "audio-detector"),
        "runtime": inferred_runtime,
        "threshold": 67,
        "source_url": candidate.source_url,
        "profile_status": "candidate",
        "enabled": False,
        "model_id": str(preset.get("model_id") or checkpoint_text or candidate.key),
        "checkpoint": checkpoint_text,
        "checkpoint_sha256": "",
        "segment_seconds": float_value(preset.get("segment_seconds"), default=4.0),
        "sample_rate": int_value(preset.get("sample_rate"), default=16000),
        "license": {
            "status": "must_review_upstream_terms",
            "source_url": candidate.source_url,
            "notes": "Check upstream license, model-card terms, and checkpoint redistribution terms before operational use.",
        },
        "validation": {
            "status": "not_validated",
            "validated_at": "",
            "datasets": [],
            "metrics": {},
            "requirements": [
                "Run audio command on local labeled audio samples.",
                "Run dataset eval on ASVspoof/MLAAD/WaveFake/RADAR-style held-out audio before trusting thresholds.",
                "Report EER/minDCF/false-positive rate by codec, language, generator, and replay/channel transform.",
            ],
        },
        "profile_contract": _audio_runtime_profile_contract(candidate, inferred_runtime),
        "readiness": _audio_runtime_profile_readiness(candidate, inferred_runtime, checkpoint_text),
        "limitations": [
            "Audio deepfake detection is not universal; codec, replay, language, speaker, and generator shift can break scores.",
            "A model profile is attached as a local candidate until calibration artifacts prove the operating threshold.",
            "Watermark profiles prove only compatible watermark presence; absence is not evidence that audio is human-made.",
        ],
    }
    if inferred_runtime in {"hf-audio-classification", "huggingface-audio-classification", "transformers-audio-classification"}:
        payload.update(
            {
                "local_files_only": True,
                "trust_remote_code": False,
                "positive_label_hints": preset.get("positive_label_hints", ["spoof", "fake", "deepfake", "synthetic", "ai"]),
                "negative_label_hints": preset.get("negative_label_hints", ["bonafide", "real", "human", "genuine"]),
                "notes": [
                    "Requires transformers/torch plus a locally cached Hugging Face audio-classification model.",
                    "Deepfake Lens treats the result as unavailable when optional dependencies or local weights are missing.",
                ],
            }
        )
    else:
        template = command_template if command_template is not None else str(preset.get("command_template") or "")
        payload.update(
            {
                "external_command": template,
                "allow_external_command": bool(allow_external_command),
                "timeout_seconds": int(timeout_seconds),
                "expected_output": {
                    "json": "{output_json} or stdout JSON with score/raw_scores/label/detail",
                    "labels": "spoof/fake/synthetic labels map toward AI; bonafide/real/human labels map toward non-AI",
                },
                "notes": [
                    "External audio model profiles are disabled unless allow_external_command=true.",
                    "Use placeholders {audio}, {path}, {output_json}, and {checkpoint}.",
                    "Several upstream projects publish checkpoints but not a stable one-line CLI; fill external_command after local repo verification.",
                ],
            }
        )
    inventory = [_asset_inventory_for_candidate(candidate, inferred_runtime, checkpoint_path)]
    payload["asset_inventory_schema"] = asset_inventory_schema()
    payload["asset_inventory"] = inventory
    payload["asset_inventory_validation"] = validate_asset_inventory(inventory)
    return payload


def write_audio_runtime_profile(
    path: Path | str,
    candidate_key: str,
    checkpoint: Path | str = "",
    *,
    runtime: str | None = None,
    command_template: str | None = None,
    allow_external_command: bool = False,
    timeout_seconds: int = 180,
) -> dict[str, object]:
    payload = build_audio_runtime_profile(
        candidate_key,
        checkpoint,
        runtime=runtime,
        command_template=command_template,
        allow_external_command=allow_external_command,
        timeout_seconds=timeout_seconds,
    )
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_audio_profile_pack(
    output_dir: Path | str,
    *,
    checkpoint_dir: Path | str | None = None,
    allow_external_command: bool = False,
) -> dict[str, object]:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    profiles = []
    for key in AUDIO_PROFILE_PACK_CANDIDATES:
        checkpoint = _checkpoint_for(key, checkpoint_dir)
        profile_path = directory / f"{key}-audio-profile.json"
        profile = write_audio_runtime_profile(
            profile_path,
            key,
            checkpoint if checkpoint_dir else "",
            allow_external_command=allow_external_command,
        )
        profiles.append(
            {
                "key": key,
                "path": str(profile_path),
                "runtime": profile.get("runtime"),
                "model_id": profile.get("model_id"),
                "readiness": profile.get("readiness", {}),
            }
        )
    payload: dict[str, object] = {
        "version": "audio-model-profile-pack-v1",
        "output_dir": str(directory),
        "allow_external_command": allow_external_command,
        "checkpoint_dir": str(Path(checkpoint_dir)) if checkpoint_dir else "",
        "profiles": profiles,
        "recommended_order": [
            "wavlm-deepfake-audio-forensics-hf",
            "deepfense-asv19-wavlm-aasist",
            "deepfense-codecfake-wavlm-aasist",
            "sonar-icml-2026",
            "audioseal-watermark",
            "havic-cvpr-2026",
        ],
        "next_commands": [
            f"python -m deepfake_lens audio sample.wav --model-path {directory / 'wavlm-deepfake-audio-forensics-hf-audio-profile.json'} --out artifacts/audio-wavlm-check.json",
            f"python -m deepfake_lens datasets --modality audio --format json",
        ],
        "guardrails": [
            "Profiles are scaffolds until model weights, licenses, command shapes, and held-out metrics are recorded.",
            "Hugging Face audio profiles must use local cached weights during analysis; scans should not download weights implicitly.",
            "DeepFense/SONAR/WaveSP/HAVIC/AudioSeal profiles remain unavailable until their local command template is filled and trusted.",
            "Use at least ASVspoof, WaveFake/MLAAD, codec/replay transforms, and in-the-wild samples before calling thresholds reliable.",
        ],
    }
    (directory / "audio-profile-pack.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload
