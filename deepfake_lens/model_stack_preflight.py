from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


def validate_model_stack_profile(profile_path: Path | str) -> dict[str, object]:
    stack_path = Path(profile_path)
    try:
        payload = json.loads(stack_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return _stack_check_failure(stack_path, "invalid_profile_json", f"model stack profile is malformed JSON: {exc}")
    except OSError as exc:
        return _stack_check_failure(stack_path, "profile_unreadable", f"model stack profile could not be read: {exc}")
    if not isinstance(payload, dict):
        return _stack_check_failure(stack_path, "invalid_profile_json", "model stack profile must be a JSON object")
    if payload.get("type") != "deepfake-lens-model-stack-v1":
        return _stack_check_failure(stack_path, "unsupported_profile_type", "profile is not a model-stack profile")
    components = _check_stack_components(payload, base_dir=stack_path.parent)
    used = [component for component in components if component.status == "used"]
    missing = [component for component in components if component.status == "missing"]
    skipped = [component for component in components if component.status == "skipped"]
    return {
        "version": "model-stack-profile-check-v1",
        "profile": str(stack_path),
        "available": bool(used),
        "score": None,
        "confidence": "unavailable",
        "model": str(payload.get("name") or "Deepfake Lens model stack"),
        "detail": _stack_check_detail(used_count=len(used), missing_count=len(missing), skipped_count=len(skipped)),
        "claim_ceiling": "unsupported",
        "failure_code": "" if used else "no_available_components",
        "components": [component.to_json() for component in components],
        "components_used": [component.to_json() for component in used],
        "components_missing": [component.to_json() for component in missing],
        "components_skipped": [component.to_json() for component in skipped],
        "limitations": [
            "Stack checks do not execute optional model runtimes or external commands.",
            "All missing or skipped components fail closed and contribute no score.",
        ],
    }


def write_model_stack_profile_check(path: Path | str, profile_path: Path | str) -> dict[str, object]:
    payload = validate_model_stack_profile(profile_path)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def stack_member_path(member: dict[str, object], *, base_dir: Path) -> Path:
    raw_path = str(member.get("path") or member.get("profile") or "").strip()
    if not raw_path:
        return Path("")
    direct_path = Path(raw_path)
    if direct_path.is_absolute() or direct_path.exists():
        return direct_path
    return base_dir / direct_path


@dataclass(frozen=True)
class _StackComponentCheck:
    key: str
    path: str
    runtime: str
    status: str
    reason: str
    executed: bool = False

    def to_json(self) -> dict[str, object]:
        return {
            "key": self.key,
            "path": self.path,
            "runtime": self.runtime,
            "status": self.status,
            "reason": self.reason,
            "executed": self.executed,
        }


def _stack_check_failure(profile_path: Path, failure_code: str, detail: str) -> dict[str, object]:
    return {
        "version": "model-stack-profile-check-v1",
        "profile": str(profile_path),
        "available": False,
        "score": None,
        "confidence": "unavailable",
        "model": "",
        "detail": detail,
        "claim_ceiling": "unsupported",
        "failure_code": failure_code,
        "components": [],
        "components_used": [],
        "components_missing": [],
        "components_skipped": [],
        "limitations": ["Invalid stack profiles fail closed and contribute no score."],
    }


def _check_stack_components(profile: dict[str, object], *, base_dir: Path) -> list[_StackComponentCheck]:
    members = profile.get("models")
    if not isinstance(members, list):
        return []
    components = []
    for member in members:
        if not isinstance(member, dict):
            components.append(_StackComponentCheck("", "", "unknown", "skipped", "stack member is not an object"))
            continue
        components.append(_check_stack_component(member, base_dir=base_dir))
    return components


def _check_stack_component(member: dict[str, object], *, base_dir: Path) -> _StackComponentCheck:
    raw_path = str(member.get("path") or member.get("profile") or "").strip()
    profile_path = stack_member_path(member, base_dir=base_dir)
    if not raw_path or not profile_path.is_file():
        return _StackComponentCheck(_component_key_from_path(profile_path), str(profile_path), "unknown", "missing", "component profile is missing")
    try:
        payload = json.loads(profile_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return _StackComponentCheck(_component_key_from_path(profile_path), str(profile_path), "unknown", "skipped", f"component profile JSON is malformed: {exc}")
    except OSError as exc:
        return _StackComponentCheck(_component_key_from_path(profile_path), str(profile_path), "unknown", "skipped", f"component profile could not be read: {exc}")
    if not isinstance(payload, dict):
        return _StackComponentCheck(_component_key_from_path(profile_path), str(profile_path), "unknown", "skipped", "component profile must be an object")
    key = str(payload.get("candidate_key") or _component_key_from_path(profile_path))
    runtime = str(payload.get("runtime") or "unknown")
    reason = _stack_component_blocker(payload, runtime=runtime, base_dir=profile_path.parent)
    if reason:
        status = "skipped" if runtime in {"external-command", "command"} and "disabled" in reason else "missing"
        return _StackComponentCheck(key, str(profile_path), runtime, status, reason)
    return _StackComponentCheck(key, str(profile_path), runtime, "used", "local profile assets are present")


def _stack_component_blocker(profile: dict[str, object], *, runtime: str, base_dir: Path) -> str:
    if runtime in {"external-command", "command"} and not bool(profile.get("allow_external_command")):
        return "external command is disabled and was not executed"
    if runtime in {"onnx", "torchscript", "external-command", "command"}:
        checkpoint = _checkpoint_path(profile, base_dir=base_dir)
        if not checkpoint.is_file():
            return f"checkpoint is missing: {checkpoint}"
    if runtime in {"huggingface-image-classification", "hf-image-classification", "transformers-image-classification"}:
        model_id = str(profile.get("model_id") or profile.get("checkpoint") or "").strip()
        local_model = Path(model_id)
        candidate = local_model if local_model.is_absolute() else base_dir / local_model
        if not candidate.exists():
            return f"local Hugging Face model cache or directory is missing: {model_id}"
    readiness = profile.get("readiness")
    if isinstance(readiness, dict) and not bool(readiness.get("executable_profile", False)):
        return str(readiness.get("status") or "profile readiness is not executable")
    return ""


def _checkpoint_path(profile: dict[str, object], *, base_dir: Path) -> Path:
    raw = str(profile.get("checkpoint") or profile.get("path") or "")
    path = Path(raw)
    if path.is_absolute():
        return path
    return base_dir / path


def _component_key_from_path(path: Path) -> str:
    return path.stem.replace("-runtime-profile", "")


def _stack_check_detail(*, used_count: int, missing_count: int, skipped_count: int) -> str:
    return f"model stack preflight used={used_count}, missing={missing_count}, skipped={skipped_count}; no runtimes were executed"
