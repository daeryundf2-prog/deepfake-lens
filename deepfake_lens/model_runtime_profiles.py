from __future__ import annotations

import json
from pathlib import Path

from .datasets import asset_inventory_schema, validate_asset_inventory
from .detector_candidate_listing import _candidate
from .detector_candidate_policy import _dependency_status_for_runtime, _license_status_for_candidate, _runtime_claim_ceiling
from .json_types import float_value, int_value
from .model_audio_profiles import build_audio_runtime_profile
from .model_runtime_common import _asset_inventory_for_candidate, _infer_runtime, _runtime_profile_contract
from .model_runtime_presets import RUNTIME_PRESETS
from .model_zero_shot_profiles import _runtime_profile_readiness


def build_runtime_profile(
    candidate_key: str,
    checkpoint: Path | str = "",
    *,
    runtime: str | None = None,
    input_size: int = 224,
    score_index: int = 1,
    command_template: str | None = None,
    allow_external_command: bool = False,
    timeout_seconds: int = 120,
) -> dict[str, object]:
    candidate = _candidate(candidate_key)
    if "audio" in candidate.media or "audio" in candidate.task:
        return build_audio_runtime_profile(
            candidate_key,
            checkpoint,
            runtime=runtime,
            command_template=command_template,
            allow_external_command=allow_external_command,
            timeout_seconds=timeout_seconds,
        )
    checkpoint_path = Path(checkpoint)
    preset = RUNTIME_PRESETS.get(candidate.key, {})
    inferred_runtime = _infer_runtime(candidate, preset, checkpoint_path) if runtime in {None, "auto"} else str(runtime)
    license_status = _license_status_for_candidate(candidate)
    claim_ceiling = _runtime_claim_ceiling(candidate, inferred_runtime)
    notes = [
        *candidate.notes,
        "Edit runtime fields after validating the exported checkpoint or official repository command.",
        "This profile does not bundle weights; it points Deepfake Lens at a local checkpoint.",
        f"Source/license must be checked before using {candidate.key} outside local experiments.",
    ]
    payload: dict[str, object] = {
        "type": "deepfake-lens-runtime-profile-v1",
        "name": candidate.name,
        "candidate_key": candidate.key,
        "adapter_family": preset.get("adapter_family", "generic-binary-image-detector"),
        "runtime": inferred_runtime,
        "threshold": 67,
        "source_url": candidate.source_url,
        "profile_status": "candidate",
        "enabled": False,
        "claim_ceiling": claim_ceiling,
        "dependency_status": _dependency_status_for_runtime(inferred_runtime),
        "license": {
            "status": license_status,
            "source_url": candidate.source_url,
            "verified": False,
            "notes": "Check upstream license and checkpoint redistribution terms before operational use.",
        },
        "checkpoint_sha256": "",
        "validation": {
            "status": "not_validated",
            "validated_at": "",
            "dataset": "",
            "metrics": {},
            "requirements": [
                "Run models --check-profile on local images.",
                "Run benchmark on a labeled clean holdout.",
                "Run benchmark or eval --robustness on transformed samples before increasing confidence claims.",
            ],
        },
        "readiness": _runtime_profile_readiness(candidate, inferred_runtime, checkpoint_path),
        "notes": notes,
    }
    if inferred_runtime in {"onnx", "torchscript"}:
        payload.update(
            {
                "checkpoint": str(checkpoint_path),
                "input_size": int_value(preset.get("input_size"), default=input_size) if input_size == 224 else input_size,
                "mean": preset.get("mean", [0.485, 0.456, 0.406]),
                "std": preset.get("std", [0.229, 0.224, 0.225]),
                "score_index": int_value(preset.get("score_index"), default=score_index) if score_index == 1 else score_index,
                "score_activation": str(preset.get("score_activation", "softmax")),
            }
        )
        for optional_key in ("positive_indices", "negative_indices", "output_labels", "resize_size", "center_crop"):
            if optional_key in preset:
                payload[optional_key] = preset[optional_key]
    elif inferred_runtime in {"external-command", "command"}:
        payload.update(
            {
                "checkpoint": str(checkpoint_path),
                "command_template": command_template or str(preset.get("command_template") or ""),
                "repo_path": str(Path(__file__).resolve().parents[1]) if candidate.key == "nonescape-2026" else "",
                "allow_external_command": bool(allow_external_command),
                "timeout_seconds": int(timeout_seconds),
                "expected_output": {
                    "json": "{output_json} with score/fake_score/probability plus optional source/source_confidence",
                    "csv": "{output_csv} first row with score/fake_score/probability columns",
                },
                "notes": [
                    *notes,
                    "External command profiles are disabled unless allow_external_command=true because they execute local code.",
                    "Use placeholders {image}, {input_image}, {input_dir}, {output_json}, {output_csv}, {output_dir}, {checkpoint}, {python}, and {repo}.",
                ],
            }
        )
    elif inferred_runtime in {"fsd", "forensic-self-descriptions"}:
        payload.update(
            {
                "attribution": bool(preset.get("attribution", True)),
                "threshold_z": float_value(preset.get("threshold_z"), default=-2.0),
                "notes": [
                    *notes,
                    "Requires the optional FSD package/API to expose FSDDetector.load(...).",
                    "When available, source/source_confidence/source_scores are merged into Deepfake Lens source attribution.",
                ],
            }
        )
    elif inferred_runtime in {"huggingface-image-classification", "hf-image-classification", "transformers-image-classification"}:
        payload.update(
            {
                "model_id": str(preset.get("model_id") or checkpoint_path),
                "local_files_only": True,
                "trust_remote_code": False,
                "positive_label_hints": preset.get("positive_label_hints", ["fake", "ai", "generated", "synthetic"]),
                "negative_label_hints": preset.get("negative_label_hints", ["real", "human", "natural", "camera"]),
                "notes": [
                    *notes,
                    "Requires transformers, torch, Pillow, and a locally cached or local-directory Hugging Face model.",
                    "Deepfake Lens sets local_files_only=true so scan/eval do not fetch models during analysis.",
                    "Calibrate this profile against a labeled local holdout before using the score operationally.",
                ],
            }
        )
    inventory = [_asset_inventory_for_candidate(candidate, inferred_runtime, checkpoint_path)]
    payload["profile_contract"] = _runtime_profile_contract(candidate, inferred_runtime, payload, inventory[0])
    payload["asset_inventory_schema"] = asset_inventory_schema()
    payload["asset_inventory"] = inventory
    payload["asset_inventory_validation"] = validate_asset_inventory(inventory)
    return payload


def write_runtime_profile(
    path: Path | str,
    candidate_key: str,
    checkpoint: Path | str = "",
    *,
    runtime: str | None = None,
    input_size: int = 224,
    score_index: int = 1,
    command_template: str | None = None,
    allow_external_command: bool = False,
    timeout_seconds: int = 120,
) -> dict[str, object]:
    payload = build_runtime_profile(
        candidate_key,
        checkpoint,
        runtime=runtime,
        input_size=input_size,
        score_index=score_index,
        command_template=command_template,
        allow_external_command=allow_external_command,
        timeout_seconds=timeout_seconds,
    )
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def activate_runtime_profile(
    profile_path: Path | str,
    *,
    checkpoint_sha256: str | None = None,
    model_card_path: str = "",
    dataset_card_path: str = "",
    license_accepted: bool = False,
) -> dict[str, object]:
    path = Path(profile_path)
    if not path.is_file():
        raise FileNotFoundError(f"runtime profile not found: {path}")
    payload: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
    checkpoint = Path(str(payload.get("checkpoint") or ""))
    if checkpoint_sha256 is not None:
        payload["checkpoint_sha256"] = checkpoint_sha256
    elif checkpoint.is_file():
        from .checkpoint_cache import sha256_file

        payload["checkpoint_sha256"] = sha256_file(checkpoint)
    elif checkpoint.is_dir():
        from .checkpoint_cache import sha256_file

        import hashlib

        dir_hasher = hashlib.sha256()
        for file_path in sorted(checkpoint.rglob("*")):
            if file_path.is_file() and not file_path.name.endswith((".pyc", ".pyo")):
                rel = file_path.relative_to(checkpoint).as_posix()
                dir_hasher.update(rel.encode("utf-8"))
                dir_hasher.update(b"\x00")
                dir_hasher.update(sha256_file(file_path).encode("utf-8"))
                dir_hasher.update(b"\x00")
        payload["checkpoint_sha256"] = dir_hasher.hexdigest()
        payload["checkpoint_type"] = "directory"
    if model_card_path:
        payload["model_card_path"] = model_card_path
    if dataset_card_path:
        payload["dataset_card_path"] = dataset_card_path
    if license_accepted:
        payload["license_accepted"] = True
        license_payload = payload.get("license")
        if isinstance(license_payload, dict):
            license_payload["verified"] = True
    has_checkpoint = bool(payload.get("checkpoint_sha256"))
    has_license = bool(payload.get("license_accepted")) or (
        isinstance(payload.get("license"), dict) and bool(payload.get("license", {}).get("verified"))
    )
    if has_checkpoint and has_license:
        payload["enabled"] = True
        payload["profile_status"] = "available"
        payload.pop("activation_blockers", None)
        payload["validation"] = {
            "status": "profile_ready",
            "validated_at": "",
            "dataset": "",
            "metrics": {},
            "requirements": [
                "Run models --check-profile on local images.",
                "Run benchmark on a labeled clean holdout.",
                "Run benchmark or eval --robustness on transformed samples before increasing confidence claims.",
            ],
        }
    else:
        payload["enabled"] = False
        payload["profile_status"] = "candidate"
        blockers = []
        if not has_checkpoint:
            blockers.append("checkpoint_sha256_required")
        if not has_license:
            blockers.append("license_acceptance_required")
        payload["activation_blockers"] = blockers
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload
