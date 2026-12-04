from __future__ import annotations

import json
from pathlib import Path

from .datasets import asset_inventory_schema


def build_default_model_stack_specs(profile_dir: Path | str) -> list[str]:
    directory = Path(profile_dir)
    return [
        f"{directory / 'community-forensics-vit-onnx-runtime-profile.json'}:3",
        f"{directory / 'ai-source-detector-onnx-runtime-profile.json'}:2",
        f"{directory / 'bombek-siglip-dinov2-hf-runtime-profile.json'}:2",
        f"{directory / 'xrayon-convnext-ai-images-detector-runtime-profile.json'}:2",
        f"{directory / 'aide-iclr-2025-runtime-profile.json'}:1",
        f"{directory / 'fsd-cvpr-2025-runtime-profile.json'}:1",
    ]


def build_model_stack_profile(model_specs: list[str], *, name: str = "Deepfake Lens detector stack", vote_threshold: int = 50) -> dict[str, object]:
    models = []
    for spec in model_specs:
        path, weight = _model_spec(spec)
        models.append({"path": path, "weight": weight})
    components = [_stack_component(row) for row in models]
    coverage = _stack_component_coverage(components)
    return {
        "type": "deepfake-lens-model-stack-v1",
        "name": name,
        "vote_threshold": vote_threshold,
        "models": models,
        "components": components,
        "component_coverage": coverage,
        "asset_inventory_schema": asset_inventory_schema(),
        "asset_inventory": [_stack_asset_inventory(row) for row in components],
        "fail_closed_checks": [
            "Stack checks inspect profile JSON and local asset inventory before execution.",
            "Missing profile files, checkpoints, model directories, optional runtimes, and disabled external commands produce unavailable/skipped components.",
            "No stack member contributes to score/readiness until its own profile check and held-out calibration pass.",
        ],
        "score_contribution_allowed": False,
        "readiness_contribution_allowed": False,
        "claim_ceiling": "unsupported",
        "failure_mode": "unavailable",
        "notes": [
            "Weighted ensemble over local detector profiles; each member can be score-map, ONNX/TorchScript, FSD, Hugging Face local-cache, or trusted external-command.",
            "Calibrate this stack on a labeled local dataset before using it for operational triage.",
        ],
    }


def write_model_stack_profile(path: Path | str, model_specs: list[str], *, name: str = "Deepfake Lens detector stack", vote_threshold: int = 50) -> dict[str, object]:
    payload = build_model_stack_profile(model_specs, name=name, vote_threshold=vote_threshold)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def activate_model_stack_profile(stack_path: Path | str) -> dict[str, object]:
    path = Path(stack_path)
    if not path.is_file():
        raise FileNotFoundError(f"model stack profile not found: {path}")
    payload: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
    components = payload.get("components")
    if not isinstance(components, list):
        components = []
    active_members: list[dict[str, object]] = []
    for component in components:
        if not isinstance(component, dict):
            continue
        profile_path = Path(str(component.get("path") or ""))
        profile = _read_stack_component_profile(profile_path)
        enabled = bool(profile.get("enabled"))
        if enabled:
            component["status"] = "active"
            component["skip_reason"] = ""
            component["claim_ceiling"] = str(profile.get("claim_ceiling") or "L2 benchmark comparison only")
            active_members.append(component)
        else:
            component["status"] = "scaffold"
            component["skip_reason"] = "component profile not enabled; run models --activate-profile first"
    active_count = len(active_members)
    if active_count > 0:
        payload["score_contribution_allowed"] = True
        payload["readiness_contribution_allowed"] = True
        payload["claim_ceiling"] = "L2 benchmark comparison only until held-out L4 gate evidence is recorded"
        payload["failure_mode"] = "active_members_present"
    else:
        payload["score_contribution_allowed"] = False
        payload["readiness_contribution_allowed"] = False
        payload["claim_ceiling"] = "unsupported"
        payload["failure_mode"] = "no_active_members"
    payload["components"] = components
    payload["active_member_count"] = active_count
    payload["active_members"] = [str(m.get("key") or m.get("path") or "") for m in active_members]
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _stack_component(row: dict[str, object]) -> dict[str, object]:
    path = str(row.get("path") or "")
    profile_path = Path(path)
    profile = _read_stack_component_profile(profile_path)
    runtime = str(profile.get("runtime") or "unknown")
    candidate_key = str(profile.get("candidate_key") or profile_path.stem.replace("-runtime-profile", ""))
    readiness = profile.get("readiness") if isinstance(profile.get("readiness"), dict) else {}
    raw_inventory = profile.get("asset_inventory")
    inventory_count = len(raw_inventory) if isinstance(raw_inventory, list) else 0
    return {
        "key": candidate_key,
        "path": path,
        "weight": row.get("weight", 1.0),
        "runtime": runtime,
        "modality": _stack_component_modality(profile),
        "status": "scaffold",
        "coverage": {
            "profile_present": profile_path.is_file(),
            "checkpoint_present": bool(readiness.get("checkpoint_present")) if isinstance(readiness, dict) else False,
            "asset_inventory_records": inventory_count,
            "heldout_metrics_present": False,
        },
        "claim_ceiling": str(profile.get("claim_ceiling") or "unsupported"),
        "skip_reason": "scaffold only; profile check must pass before scoring",
    }


def _read_stack_component_profile(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    return payload


def _stack_component_modality(profile: dict[str, object]) -> str:
    contract = profile.get("profile_contract")
    if not isinstance(contract, dict):
        return "image"
    input_format = contract.get("input_format")
    if not isinstance(input_format, dict):
        return "image"
    return str(input_format.get("media") or "image")


def _stack_component_coverage(components: list[dict[str, object]]) -> dict[str, object]:
    runtimes = sorted({str(component.get("runtime") or "unknown") for component in components})
    modalities = sorted({str(component.get("modality") or "image") for component in components})
    return {
        "component_count": len(components),
        "runtimes": runtimes,
        "modalities": modalities,
        "profile_present_count": sum(1 for component in components if bool(_coverage_value(component, "profile_present"))),
        "checkpoint_present_count": sum(1 for component in components if bool(_coverage_value(component, "checkpoint_present"))),
        "heldout_metrics_present_count": 0,
    }


def _coverage_value(component: dict[str, object], key: str) -> object:
    coverage = component.get("coverage")
    if not isinstance(coverage, dict):
        return False
    return coverage.get(key, False)


def _stack_asset_inventory(component: dict[str, object]) -> dict[str, object]:
    return {
        "asset_type": "model-profile",
        "name": str(component.get("key") or component.get("path") or "stack component"),
        "url": "",
        "license": "must_review_upstream_terms",
        "checksum_sha256": "",
        "version_or_date": "stack-scaffold",
        "citation": "",
        "local_path": str(component.get("path") or ""),
        "redistribution": "needs_review",
        "install_mode": "manual-gated",
        "commercial_use": "needs_review",
        "runtime": str(component.get("runtime") or "unknown"),
        "component_status": str(component.get("status") or "scaffold"),
    }


def _model_spec(spec: str) -> tuple[str, float]:
    raw = spec.strip()
    if not raw:
        raise ValueError("model stack spec cannot be empty")
    path = raw
    weight = 1.0
    if ":" in raw:
        left, right = raw.rsplit(":", 1)
        try:
            weight = float(right)
            path = left
        except ValueError:
            path = raw
            weight = 1.0
    if weight < 0:
        raise ValueError("model stack weight must be non-negative")
    return path, weight
