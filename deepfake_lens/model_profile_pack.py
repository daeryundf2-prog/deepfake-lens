from __future__ import annotations

import json
from pathlib import Path

from .cards import write_model_data_card
from .detector_candidate_data import PROFILE_PACK_CANDIDATES
from .model_runtime_common import _checkpoint_for
from .model_runtime_presets import RUNTIME_PRESETS
from .model_runtime_profiles import write_runtime_profile
from .model_stack_profiles import build_default_model_stack_specs as _build_default_model_stack_specs
from .model_stack_profiles import build_model_stack_profile as _build_model_stack_profile
from .model_stack_profiles import write_model_stack_profile as _write_model_stack_profile


def build_default_model_stack_specs(profile_dir: Path | str) -> list[str]:
    return _build_default_model_stack_specs(profile_dir)


def build_model_stack_profile(model_specs: list[str], *, name: str = "Deepfake Lens detector stack", vote_threshold: int = 50) -> dict[str, object]:
    return _build_model_stack_profile(model_specs, name=name, vote_threshold=vote_threshold)


def write_model_stack_profile(path: Path | str, model_specs: list[str], *, name: str = "Deepfake Lens detector stack", vote_threshold: int = 50) -> dict[str, object]:
    return _write_model_stack_profile(path, model_specs, name=name, vote_threshold=vote_threshold)


def write_profile_pack(
    output_dir: Path | str,
    *,
    checkpoint_dir: Path | str | None = None,
    allow_external_command: bool = False,
) -> dict[str, object]:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    profiles = []
    model_cards = []
    for key in PROFILE_PACK_CANDIDATES:
        runtime = str(RUNTIME_PRESETS.get(key, {}).get("native_runtime") or "auto")
        checkpoint = _checkpoint_for(key, checkpoint_dir)
        profile_path = directory / f"{key}-runtime-profile.json"
        profile = write_runtime_profile(
            profile_path,
            key,
            checkpoint,
            runtime=runtime,
            allow_external_command=allow_external_command if runtime == "external-command" else False,
        )
        model_card_path = directory / f"{key}-model-card.json"
        model_card = write_model_data_card(model_card_path, model_path=profile_path)
        model_cards.append(
            {
                "key": key,
                "path": str(model_card_path),
                "version": model_card["version"],
            }
        )
        profiles.append(
            {
                "key": key,
                "path": str(profile_path),
                "model_card_path": str(model_card_path),
                "runtime": profile.get("runtime"),
                "profile_status": profile.get("profile_status"),
                "readiness": profile.get("readiness", {}),
            }
        )
    stack_specs = {
        "aide-spai": [
            f"{directory / 'aide-iclr-2025-runtime-profile.json'}:1",
            f"{directory / 'spai-cvpr-2025-runtime-profile.json'}:1",
        ],
        "aide-cospy-bfree-spai": [
            f"{directory / 'aide-iclr-2025-runtime-profile.json'}:2",
            f"{directory / 'cospy-cvpr-2025-runtime-profile.json'}:2",
            f"{directory / 'bfree-cvpr-2025-runtime-profile.json'}:1",
            f"{directory / 'spai-cvpr-2025-runtime-profile.json'}:2",
        ],
        "strong-open-detectors": [
            f"{directory / 'community-forensics-vit-onnx-runtime-profile.json'}:3",
            f"{directory / 'ai-source-detector-onnx-runtime-profile.json'}:2",
            f"{directory / 'smogy-ai-images-onnx-runtime-profile.json'}:2",
            f"{directory / 'capcheck-ai-image-onnx-runtime-profile.json'}:1",
            f"{directory / 'ai-vs-deepfake-real-onnx-runtime-profile.json'}:1",
            f"{directory / 'aide-iclr-2025-runtime-profile.json'}:2",
            f"{directory / 'nonescape-2026-runtime-profile.json'}:2",
            f"{directory / 'dda-neurips-2025-runtime-profile.json'}:2",
            f"{directory / 'spai-cvpr-2025-runtime-profile.json'}:1",
            f"{directory / 'bombek-siglip-dinov2-hf-runtime-profile.json'}:1",
            f"{directory / 'xrayon-convnext-ai-images-detector-runtime-profile.json'}:1",
        ],
        "strong-onnx-local": [
            f"{directory / 'community-forensics-vit-onnx-runtime-profile.json'}:3",
            f"{directory / 'smogy-ai-images-onnx-runtime-profile.json'}:2",
            f"{directory / 'ai-source-detector-onnx-runtime-profile.json'}:2",
            f"{directory / 'capcheck-ai-image-onnx-runtime-profile.json'}:1",
            f"{directory / 'ai-vs-deepfake-real-onnx-runtime-profile.json'}:1",
        ],
        "hf-local-cached": [
            f"{directory / 'bombek-siglip-dinov2-hf-runtime-profile.json'}:2",
            f"{directory / 'xrayon-convnext-ai-images-detector-runtime-profile.json'}:2",
            f"{directory / 'capcheck-ai-image-hf-runtime-profile.json'}:1",
            f"{directory / 'itsnotai-v2-hf-runtime-profile.json'}:1",
        ],
        "aide-spai-fsd": [
            f"{directory / 'aide-iclr-2025-runtime-profile.json'}:2",
            f"{directory / 'spai-cvpr-2025-runtime-profile.json'}:2",
            f"{directory / 'fsd-cvpr-2025-runtime-profile.json'}:1",
        ],
        "source-attribution-lida-fsd": [
            f"{directory / 'fsd-cvpr-2025-runtime-profile.json'}:2",
            f"{directory / 'lida-cvpr-2026-runtime-profile.json'}:2",
        ],
        "ar-specialist-d3qe": [
            f"{directory / 'd3qe-iccv-2025-runtime-profile.json'}:2",
            f"{directory / 'dda-neurips-2025-runtime-profile.json'}:1",
            f"{directory / 'nonescape-2026-runtime-profile.json'}:1",
        ],
        "aide-spai-dual-clide": [
            f"{directory / 'aide-iclr-2025-runtime-profile.json'}:1",
            f"{directory / 'spai-cvpr-2025-runtime-profile.json'}:1",
            f"{directory / 'dual-path-2026-runtime-profile.json'}:1",
            f"{directory / 'clide-wacv-2026-runtime-profile.json'}:1",
        ],
    }
    stacks = []
    for name, specs in stack_specs.items():
        path = directory / f"{name}-stack.json"
        payload = write_model_stack_profile(path, specs, name=f"Deepfake Lens {name} detector stack")
        stacks.append({"name": name, "path": str(path), "models": payload["models"]})
    payload: dict[str, object] = {
        "version": "model-profile-pack-v1",
        "output_dir": str(directory),
        "allow_external_command": allow_external_command,
        "checkpoint_dir": str(Path(checkpoint_dir)) if checkpoint_dir else "",
        "profiles": profiles,
        "model_cards": model_cards,
        "stacks": stacks,
        "next_commands": [
            f"python -m deepfake_lens models --check-profile {profiles[0]['path']} --check-image fixtures/deepfake-lens-sample",
            f"python -m deepfake_lens benchmark fixtures/deepfake-lens-sample --pixel-modes off,deep --model-path {directory / 'aide-spai-fsd-stack.json'} --json-out artifacts/profile-pack-benchmark.json",
        ],
        "guardrails": [
            "Profiles are scaffolds until checkpoint paths, licenses, checksums, and benchmark metrics are filled in.",
            "External-command adapters execute local code only when allow_external_command=true.",
            "FSD remains optional and fail-closed when its package/API is unavailable.",
            "Hugging Face profiles use local_files_only=true; scans and evals must not fetch model weights during analysis.",
            "AIDE/SPAI/DDA/LIDA/D3QE/Dual-Path/CLIDE profiles remain unavailable until their official repo, checkpoint, checksum, and local benchmark evidence are recorded.",
            "Nonescape ONNX is the fastest new local candidate, but its output shape/checksum still needs to be recorded before scores are trusted.",
        ],
    }
    (directory / "profile-pack.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload
