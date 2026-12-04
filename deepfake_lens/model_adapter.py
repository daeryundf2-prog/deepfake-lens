from __future__ import annotations

import csv
import hashlib
import importlib
import json
import math
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Protocol, runtime_checkable

from .detector_model import DETECTOR_MODEL_TYPE, predict_pixel_detector
from .model_stack_preflight import stack_member_path
from .model_stack_preflight import validate_model_stack_profile as _validate_model_stack_profile
from .model_stack_preflight import write_model_stack_profile_check as _write_model_stack_profile_check
from .source_model import SOURCE_MODEL_TYPE, predict_source_attribution


@runtime_checkable
class _OnnxInput(Protocol):
    name: str


@runtime_checkable
class _OnnxSession(Protocol):
    def get_inputs(self) -> list[_OnnxInput]: ...

    def run(self, output_names: object, input_feed: dict[str, object]) -> list[object]: ...


_ONNX_SESSION_CACHE: dict[str, tuple[_OnnxSession, str]] = {}


def _required_int(value: object) -> int:
    if isinstance(value, bool | int | float | str):
        return int(value)
    raise TypeError(f"expected int-compatible value, got {type(value).__name__}")


def _required_float(value: object) -> float:
    if isinstance(value, bool | int | float | str):
        return float(value)
    raise TypeError(f"expected float-compatible value, got {type(value).__name__}")


def _profile_int(profile: dict[str, object], key: str, default: int) -> int:
    return _required_int(profile.get(key, default) or default)


def _profile_float(profile: dict[str, object], key: str, default: float) -> float:
    return _required_float(profile.get(key, default) or default)


def _float_mapping(value: object) -> dict[str, float]:
    if not isinstance(value, dict):
        return {}
    return {str(key): _required_float(item) for key, item in value.items()}


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


@dataclass(frozen=True)
class ExternalModelAnalysis:
    available: bool
    score: int
    confidence: str
    model: str
    detail: str
    limitations: list[str] = field(default_factory=list)
    failure_code: str = ""
    claim_ceiling: str = "L2 model-score-only"
    source_attribution: str = ""
    source_confidence: float | None = None
    source_scores: dict[str, float] = field(default_factory=dict)
    source_top_matches: list[dict[str, object]] = field(default_factory=list)
    source_prototype_matches: list[dict[str, object]] = field(default_factory=list)
    source_unknown_reason: str = ""

    def __post_init__(self) -> None:
        if self.available:
            if not self.claim_ceiling:
                object.__setattr__(self, "claim_ceiling", "L2 model-score-only")
            return
        object.__setattr__(self, "score", 0)
        object.__setattr__(self, "confidence", "unavailable")
        if not self.failure_code:
            object.__setattr__(self, "failure_code", "unavailable")
        object.__setattr__(self, "claim_ceiling", "unsupported")


def analyze_external_model(path: Path | str, model_path: Path | str | None) -> ExternalModelAnalysis | None:
    if model_path is None:
        return None

    image_path = Path(path)
    model_file = Path(model_path)
    if model_file.suffix.lower() in {".pt", ".pth", ".onnx", ".torchscript"}:
        runtime = "onnx" if model_file.suffix.lower() == ".onnx" else "torchscript"
        return _score_from_runtime_profile({"runtime": runtime, "checkpoint": str(model_file), "name": model_file.name}, image_path, base_dir=model_file.parent)

    try:
        profile = json.loads(model_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return ExternalModelAnalysis(
            available=False,
            score=0,
            confidence="unavailable",
            model=str(model_file),
            detail=f"model profile could not be read: {exc}",
        )

    model_name = str(profile.get("name") or profile.get("model") or model_file.name)
    if profile.get("type") == DETECTOR_MODEL_TYPE:
        return _score_from_pixel_detector_profile(profile, image_path)
    if profile.get("type") == SOURCE_MODEL_TYPE:
        return _score_from_source_attribution_profile(profile, image_path)
    if profile.get("type") == "deepfake-lens-model-stack-v1":
        return _score_from_model_stack(profile, image_path, base_dir=model_file.parent)
    score_payload = _payload_from_score_map(profile, image_path)
    if score_payload is not None:
        return _analysis_from_payload(score_payload, model_name, f"external model profile supplied mapped score for {image_path.name}")
    score = _score_from_score_map(profile, image_path)
    if score is None:
        score = _score_from_sidecar(profile, image_path)
    if score is None:
        runtime_result = _score_from_runtime_profile(profile, image_path, base_dir=model_file.parent)
        if runtime_result is not None:
            return runtime_result
    if score is None:
        return ExternalModelAnalysis(
            available=False,
            score=0,
            confidence="unavailable",
            model=model_name,
            detail="model profile loaded, but no per-file score was available.",
            limitations=["Use score_map entries or a .model.json sidecar for external detector scores."],
        )

    return ExternalModelAnalysis(
        available=True,
        score=score,
        confidence=_confidence_for_score(score),
        model=model_name,
        detail=f"external model profile supplied score={score}.",
    )


def validate_model_profile(profile_path: Path | str, image_path: Path | str) -> dict[str, object]:
    resolved_image = _validation_image_path(Path(image_path))
    if resolved_image is None:
        return {
            "version": "model-profile-check-v1",
            "profile": str(Path(profile_path)),
            "image": str(Path(image_path)),
            "available": False,
            "score": None,
            "confidence": "unavailable",
            "model": "",
            "detail": "no supported image file found for profile validation",
            "claim_ceiling": "unsupported",
            "source_attribution": "",
            "source_confidence": None,
            "source_scores": {},
            "source_top_matches": [],
            "source_prototype_matches": [],
            "source_unknown_reason": "no supported image file found for profile validation",
            "failure_code": "unsupported_validation_image",
            "limitations": ["Pass --check-image as a single image or a folder containing PNG/JPEG/WebP files."],
        }
    result = analyze_external_model(resolved_image, profile_path)
    return {
        "version": "model-profile-check-v1",
        "profile": str(Path(profile_path)),
        "image": str(resolved_image),
        "available": bool(result and result.available),
        "score": result.score if result else None,
        "confidence": result.confidence if result else "unavailable",
        "model": result.model if result else "",
        "detail": result.detail if result else "no model result",
        "claim_ceiling": result.claim_ceiling if result else "unsupported",
        "source_attribution": result.source_attribution if result else "",
        "source_confidence": result.source_confidence if result else None,
        "source_scores": result.source_scores if result else {},
        "source_top_matches": result.source_top_matches if result else [],
        "source_prototype_matches": result.source_prototype_matches if result else [],
        "source_unknown_reason": result.source_unknown_reason if result else "",
        "failure_code": result.failure_code if result and not result.available else "",
        "limitations": result.limitations if result else [],
    }


def write_model_profile_check(path: Path | str, profile_path: Path | str, image_path: Path | str) -> dict[str, object]:
    payload = validate_model_profile(profile_path, image_path)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def validate_model_stack_profile(profile_path: Path | str) -> dict[str, object]:
    return _validate_model_stack_profile(profile_path)


def write_model_stack_profile_check(path: Path | str, profile_path: Path | str) -> dict[str, object]:
    return _write_model_stack_profile_check(path, profile_path)


def load_model_threshold(model_path: Path | str | None) -> int | None:
    if model_path is None:
        return None
    model_file = Path(model_path)
    if model_file.suffix.lower() != ".json":
        return None
    try:
        profile = json.loads(model_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    value = profile.get("threshold")
    if isinstance(value, (int, float)):
        return max(0, min(100, int(round(float(value)))))
    return None


def _score_from_runtime_profile(profile: dict[str, object], image_path: Path, *, base_dir: Path) -> ExternalModelAnalysis | None:
    runtime = str(profile.get("runtime") or "").lower()
    model_name = str(profile.get("name") or profile.get("model") or "external model adapter")
    preflight = _runtime_profile_preflight_failure(profile, base_dir=base_dir, model_name=model_name)
    if preflight is not None:
        return preflight
    if runtime in {"external-command", "command"}:
        return _score_from_external_command(profile, image_path, base_dir=base_dir)
    if runtime in {"fsd", "forensic-self-descriptions"}:
        return _score_from_fsd(profile, image_path)
    if runtime in {"huggingface-image-classification", "hf-image-classification", "transformers-image-classification"}:
        return _score_from_huggingface_image_classification(profile, image_path, base_dir=base_dir)
    if runtime not in {"onnx", "torchscript"}:
        return None
    checkpoint = _checkpoint_path(profile, base_dir=base_dir)
    model_name = str(profile.get("name") or profile.get("model") or checkpoint.name)
    if not checkpoint.exists():
        return _with_runtime_fallback(
            profile,
            image_path,
            base_dir,
            ExternalModelAnalysis(
                available=False,
                score=0,
                confidence="unavailable",
                model=model_name,
                detail=f"{runtime} checkpoint was not found: {checkpoint}",
                limitations=["Use an absolute checkpoint path or a path relative to the model profile."],
                failure_code="checkpoint_missing",
            ),
        )
    try:
        array = _preprocess_image(image_path, profile)
        values = _run_onnx(checkpoint, array, profile) if runtime == "onnx" else _run_torchscript(checkpoint, array)
        payload = _payload_from_runtime_outputs(values, profile)
        score = _required_int(payload["score"])
    except ImportError as exc:
        return _with_runtime_fallback(
            profile,
            image_path,
            base_dir,
            ExternalModelAnalysis(
                available=False,
                score=0,
                confidence="unavailable",
                model=model_name,
                detail=f"{runtime} runtime is optional and not installed: {exc}",
                limitations=["Install Pillow plus onnxruntime or torch in the local environment to enable neural inference."],
                failure_code="optional_dependency_missing",
            ),
        )
    except Exception as exc:  # noqa: BLE001 - model runtimes fail in many library-specific ways.
        return _with_runtime_fallback(
            profile,
            image_path,
            base_dir,
            ExternalModelAnalysis(
                available=False,
                score=0,
                confidence="unavailable",
                model=model_name,
                detail=f"{runtime} inference failed: {exc}",
                limitations=["Verify input_size, mean/std, input_name, score_index/positive_indices, and checkpoint compatibility."],
                failure_code="runtime_error",
            ),
        )
    return ExternalModelAnalysis(
        available=True,
        score=score,
        confidence=_confidence_for_score(score),
        model=model_name,
        detail=f"{runtime} runtime supplied score={score} ({profile.get('adapter_family', 'generic-adapter')}).",
        source_attribution=str(payload.get("source_attribution") or ""),
        source_confidence=_optional_float(payload.get("source_confidence")),
        source_scores=_float_mapping(payload.get("source_scores")),
    )


def _with_runtime_fallback(
    profile: dict[str, object],
    image_path: Path,
    base_dir: Path,
    primary_failure: ExternalModelAnalysis,
) -> ExternalModelAnalysis:
    fallback_result = _try_runtime_fallbacks(profile, image_path, base_dir=base_dir)
    if fallback_result is None:
        return primary_failure
    if fallback_result.available:
        return replace(
            fallback_result,
            detail=f"{fallback_result.detail}; primary failure: {primary_failure.detail}",
            limitations=[
                *primary_failure.limitations,
                f"primary failure: {primary_failure.detail}",
                *fallback_result.limitations,
            ],
        )
    return ExternalModelAnalysis(
        available=False,
        score=0,
        confidence="unavailable",
        model=primary_failure.model,
        detail=f"{primary_failure.detail}; fallback: {fallback_result.detail}",
        limitations=[*primary_failure.limitations, *fallback_result.limitations],
    )


def _try_runtime_fallbacks(profile: dict[str, object], image_path: Path, *, base_dir: Path) -> ExternalModelAnalysis | None:
    fallbacks = profile.get("fallbacks")
    if not isinstance(fallbacks, list) or not fallbacks:
        return None
    failures = []
    for fallback in fallbacks:
        if not isinstance(fallback, dict):
            continue
        fallback_profile = {**profile, **fallback}
        fallback_profile.pop("fallbacks", None)
        result = _score_from_runtime_profile(fallback_profile, image_path, base_dir=base_dir)
        if result and result.available:
            return result
        if result:
            failures.append(result.detail)
    if failures:
        return ExternalModelAnalysis(
            available=False,
            score=0,
            confidence="unavailable",
            model=str(profile.get("name") or "model fallback stack"),
            detail="all runtime fallbacks failed",
            limitations=failures[:5],
        )
    return None


def _score_from_model_stack(profile: dict[str, object], image_path: Path, *, base_dir: Path) -> ExternalModelAnalysis:
    members = profile.get("models")
    if not isinstance(members, list) or not members:
        return ExternalModelAnalysis(False, 0, "unavailable", str(profile.get("name", "model stack")), "model stack has no members")
    results = []
    weighted_total = 0.0
    total_weight = 0.0
    votes = 0
    limitations = []
    source_candidates: list[tuple[float, str, dict[str, float]]] = []
    for member in members:
        if not isinstance(member, dict):
            continue
        weight = float(member.get("weight", 1.0) or 1.0)
        path = stack_member_path(member, base_dir=base_dir)
        if not path.exists():
            limitations.append(f"{path}: model stack member not found")
            continue
        result = analyze_external_model(image_path, path)
        if not result or not result.available:
            limitations.append(f"{path}: {result.detail if result else 'no result'}")
            continue
        results.append({"path": str(path), "weight": weight, "score": result.score, "model": result.model})
        weighted_total += result.score * max(0.0, weight)
        total_weight += max(0.0, weight)
        votes += 1 if result.score >= _profile_int(profile, "vote_threshold", 50) else 0
        if result.source_attribution:
            source_candidates.append((float(result.source_confidence or 0.0), result.source_attribution, result.source_scores))
    if total_weight <= 0:
        return ExternalModelAnalysis(False, 0, "unavailable", str(profile.get("name", "model stack")), "no available model stack members", limitations=limitations)
    score = max(0, min(100, int(round(weighted_total / total_weight))))
    vote_text = f"{votes}/{len(results)} model votes above threshold"
    source = max(source_candidates, default=(0.0, "", {}), key=lambda item: item[0])
    return ExternalModelAnalysis(
        True,
        score,
        _confidence_for_score(score),
        str(profile.get("name") or "Deepfake Lens model stack"),
        f"weighted ensemble score={score}; {vote_text}.",
        limitations=limitations,
        source_attribution=source[1],
        source_confidence=source[0] or None,
        source_scores=source[2],
    )


def _runtime_profile_preflight_failure(profile: dict[str, object], *, base_dir: Path, model_name: str) -> ExternalModelAnalysis | None:
    if _profile_is_license_gated(profile):
        return ExternalModelAnalysis(
            False,
            0,
            "unavailable",
            model_name,
            "model profile is gated by upstream license or terms acceptance.",
            limitations=["Record license approval and set license_accepted=true before enabling this local profile."],
            failure_code="license_gated",
        )
    expected_checksum = _profile_checksum(profile)
    if not expected_checksum:
        return None
    checkpoint = _checkpoint_path(profile, base_dir=base_dir)
    if not checkpoint.is_file():
        return None
    actual_checksum = _sha256(checkpoint)
    if actual_checksum != expected_checksum:
        return ExternalModelAnalysis(
            False,
            0,
            "unavailable",
            model_name,
            f"checkpoint checksum mismatch for {checkpoint}",
            limitations=["Re-download the checkpoint from the recorded source or update the profile checksum after review."],
            failure_code="checksum_mismatch",
        )
    return None


def _profile_is_license_gated(profile: dict[str, object]) -> bool:
    if bool(profile.get("license_accepted") or profile.get("terms_accepted")):
        return False
    if bool(profile.get("license_gated") or profile.get("terms_gated") or profile.get("requires_license_acceptance")):
        return True
    license_payload = profile.get("license")
    if not isinstance(license_payload, dict):
        return False
    status = str(license_payload.get("status") or "").strip().lower()
    return status in {"gated", "requires_acceptance", "manual-gated", "manual_gated", "restricted"}


def _profile_checksum(profile: dict[str, object]) -> str:
    for key in ("checkpoint_sha256", "checksum_sha256", "sha256"):
        value = str(profile.get(key) or "").strip().lower()
        if len(value) == 64 and all(character in "0123456789abcdef" for character in value):
            return value
    return ""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _score_from_external_command(profile: dict[str, object], image_path: Path, *, base_dir: Path) -> ExternalModelAnalysis:
    model_name = str(profile.get("name") or profile.get("model") or "external command adapter")
    if not bool(profile.get("allow_external_command", False)):
        return ExternalModelAnalysis(
            False,
            0,
            "unavailable",
            model_name,
            "external command adapter is disabled by profile.",
            limitations=["Set allow_external_command=true only for trusted local adapter profiles."],
            failure_code="external_command_disabled",
        )
    template = str(profile.get("command_template") or profile.get("command") or "").strip()
    if not template:
        return ExternalModelAnalysis(False, 0, "unavailable", model_name, "external command profile has no command_template", failure_code="command_template_missing")
    timeout = _profile_int(profile, "timeout_seconds", 120)
    with tempfile.TemporaryDirectory(prefix="deepfake-lens-model-") as tmp:
        temp_dir = Path(tmp)
        input_dir = temp_dir / "input"
        output_dir = temp_dir / "output"
        input_dir.mkdir()
        output_dir.mkdir()
        input_image = input_dir / image_path.name
        try:
            shutil.copy2(image_path, input_image)
        except OSError:
            input_image = image_path
        output_json = output_dir / "result.json"
        output_csv = output_dir / "predictions.csv"
        checkpoint = _checkpoint_path(profile, base_dir=base_dir)
        command_text = template.format(
            image=_shell_quote(image_path),
            input_image=_shell_quote(input_image),
            input_dir=_shell_quote(input_dir),
            output_json=_shell_quote(output_json),
            output_csv=_shell_quote(output_csv),
            output_dir=_shell_quote(output_dir),
            checkpoint=_shell_quote(checkpoint),
            python=_shell_quote(Path(sys.executable)),
            repo=_shell_quote(base_dir),
        )
        try:
            completed = subprocess.run(
                _split_external_command(command_text),
                cwd=str(Path(str(profile.get("repo_path") or base_dir)).expanduser()),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
        )
        except subprocess.TimeoutExpired as exc:
            return ExternalModelAnalysis(False, 0, "unavailable", model_name, f"external command timed out after {timeout}s: {exc}", failure_code="timeout")
        except OSError as exc:
            return ExternalModelAnalysis(False, 0, "unavailable", model_name, f"external command failed to launch: {exc}", failure_code="external_command_failed")
        payload = _external_payload_from_outputs(output_json, output_csv, output_dir, completed.stdout)
        if completed.returncode != 0 and payload is None:
            return ExternalModelAnalysis(
                False,
                0,
                "unavailable",
                model_name,
                f"external command exited with {completed.returncode}: {completed.stderr.strip()[:500]}",
                failure_code="external_command_failed",
            )
        if payload is None:
            return ExternalModelAnalysis(False, 0, "unavailable", model_name, "external command produced malformed or no parseable score output", failure_code="malformed_output")
        return _analysis_from_payload(payload, model_name, f"external command supplied score for {image_path.name}")


def _score_from_fsd(profile: dict[str, object], image_path: Path) -> ExternalModelAnalysis:
    model_name = str(profile.get("name") or "Forensic Self-Descriptions")
    try:
        fsd = importlib.import_module("fsd")
        detector_cls = getattr(fsd, "FSDDetector")
        attribution = bool(profile.get("attribution", True))
        detector = detector_cls.load(attribution=attribution)
        result = detector.attribute(str(image_path)) if attribution else detector.score(str(image_path))
    except ImportError as exc:
        return ExternalModelAnalysis(
            False,
            0,
            "unavailable",
            model_name,
            f"FSD package is optional and not installed: {exc}",
            limitations=["Install the optional FSD package and verify FSDDetector.load(...)."],
            failure_code="optional_dependency_missing",
        )
    except Exception as exc:  # noqa: BLE001 - optional detector APIs can fail in library-specific ways.
        return ExternalModelAnalysis(False, 0, "unavailable", model_name, f"FSD inference failed: {exc}", failure_code="runtime_error")
    source = str(getattr(result, "source", "") or "")
    source_confidence = _optional_float(getattr(result, "confidence", None))
    raw_scores = getattr(result, "scores", {})
    source_scores = {str(key): float(value) for key, value in raw_scores.items()} if isinstance(raw_scores, dict) else {}
    if hasattr(result, "is_fake"):
        score = 90 if bool(getattr(result, "is_fake")) else 10
    elif hasattr(result, "z_score"):
        threshold = _profile_float(profile, "threshold_z", -2.0)
        z_score = float(getattr(result, "z_score"))
        score = _normalize_score(1.0 / (1.0 + math.exp(-max(-80.0, min(80.0, (threshold - z_score) * 1.5))))) or 0
    else:
        score = _normalize_score(getattr(result, "score", None)) or 0
    return ExternalModelAnalysis(
        True,
        score,
        _confidence_for_score(score),
        model_name,
        f"FSD adapter supplied score={score}.",
        source_attribution=source,
        source_confidence=source_confidence,
        source_scores=source_scores,
    )


def _split_external_command(command_text: str) -> list[str]:
    parts = shlex.split(command_text)
    if not parts:
        return []
    executable = parts[0]
    if _is_executable_path(Path(executable)) or shutil.which(executable):
        return parts
    # Local venv paths can contain spaces. Recover the longest leading token
    # sequence that forms an executable path before falling back.
    for index in range(min(len(parts), 8), 1, -1):
        candidate = " ".join(parts[:index])
        if _is_executable_path(Path(candidate)):
            return [candidate, *parts[index:]]
    return parts


def _is_executable_path(path: Path) -> bool:
    return path.exists() and path.is_file() and os.access(path, os.X_OK)


def _score_from_huggingface_image_classification(profile: dict[str, object], image_path: Path, *, base_dir: Path) -> ExternalModelAnalysis:
    model_id = str(profile.get("model_id") or profile.get("checkpoint") or profile.get("path") or profile.get("model") or "").strip()
    model_name = str(profile.get("name") or model_id or "Hugging Face image classifier")
    if not model_id:
        return ExternalModelAnalysis(False, 0, "unavailable", model_name, "Hugging Face profile has no model_id or checkpoint")
    local_model = Path(model_id)
    if not local_model.is_absolute():
        candidate = base_dir / local_model
        if candidate.exists():
            model_id = str(candidate)
    local_files_only = bool(profile.get("local_files_only", True))
    try:
        image_module = importlib.import_module("PIL.Image")
        transformers = importlib.import_module("transformers")
        auto_model_cls = getattr(transformers, "AutoModelForImageClassification", None)
        auto_processor_cls = getattr(transformers, "AutoProcessor", None)
        if auto_model_cls is not None and auto_processor_cls is not None and local_files_only:
            model_obj = auto_model_cls.from_pretrained(model_id, local_files_only=True)
            processor_obj = auto_processor_cls.from_pretrained(model_id, local_files_only=True)
            with image_module.open(image_path) as image:
                inputs = processor_obj(images=image.convert("RGB"), return_tensors="pt")
            import torch as _torch
            with _torch.no_grad():
                outputs = model_obj(**inputs)
            logits = outputs.logits
            probs = _torch.nn.functional.softmax(logits, dim=-1)
            id2label = model_obj.config.id2label if hasattr(model_obj.config, "id2label") else {}
            result = []
            for idx in range(probs.shape[-1]):
                label = str(id2label.get(idx, str(idx)))
                result.append({"label": label, "score": float(probs[0, idx].item())})
        else:
            pipeline = getattr(transformers, "pipeline")
            classifier = pipeline(
                "image-classification",
                model=model_id,
                local_files_only=local_files_only,
                trust_remote_code=bool(profile.get("trust_remote_code", False)),
            )
            with image_module.open(image_path) as image:
                result = classifier(image.convert("RGB"))
    except ImportError as exc:
        return ExternalModelAnalysis(
            False,
            0,
            "unavailable",
            model_name,
            f"Hugging Face image runtime is optional and not installed: {exc}",
            limitations=["Install transformers, torch, and the model files locally before enabling this profile."],
            failure_code="optional_dependency_missing",
        )
    except Exception as exc:  # noqa: BLE001 - optional model runtimes fail in library-specific ways.
        offline_note = "local_files_only=true; cache or pass a local model directory" if local_files_only else "verify model id and runtime dependencies"
        return ExternalModelAnalysis(
            False,
            0,
            "unavailable",
            model_name,
            f"Hugging Face image inference failed: {exc}",
            limitations=[offline_note],
            failure_code="runtime_error",
        )
    payloads = result if isinstance(result, list) else [result]
    score = _score_from_hf_labels(payloads, profile)
    if score is None:
        return ExternalModelAnalysis(
            False,
            0,
            "unavailable",
            model_name,
            "Hugging Face image classifier returned no recognizable real/fake labels",
            limitations=["Set positive_label_hints or negative_label_hints in the runtime profile."],
        )
    top = sorted(
        [row for row in payloads if isinstance(row, dict)],
        key=lambda row: float(row.get("score", 0.0) or 0.0),
        reverse=True,
    )[:5]
    label_text = ", ".join(f"{row.get('label', '')}:{float(row.get('score', 0.0) or 0.0):.3f}" for row in top)
    return ExternalModelAnalysis(
        True,
        score,
        _confidence_for_score(score),
        model_name,
        f"Hugging Face image classifier supplied score={score}; top labels: {label_text}.",
        limitations=["Hugging Face profiles run local cached models only by default; calibrate on a labeled holdout before trusting scores."],
    )


def _score_from_hf_labels(payloads: list[object], profile: dict[str, object]) -> int | None:
    positive_hints = _label_hints(
        profile.get("positive_label_hints"),
        default=("fake", "ai", "generated", "synthetic", "aigc", "deepfake", "computer generated"),
    )
    negative_hints = _label_hints(
        profile.get("negative_label_hints"),
        default=("real", "human", "natural", "camera", "authentic", "photograph"),
    )
    positive_scores = []
    negative_scores = []
    for payload in payloads:
        if not isinstance(payload, dict):
            continue
        label = str(payload.get("label") or "").strip().lower()
        probability = _optional_float(payload.get("score"))
        if probability is None:
            continue
        if any(hint in label for hint in positive_hints):
            positive_scores.append(probability)
        if any(hint in label for hint in negative_hints):
            negative_scores.append(probability)
    if positive_scores:
        return _normalize_score(max(positive_scores))
    if negative_scores:
        return _normalize_score(1.0 - max(negative_scores))
    return None


def _label_hints(value: object, *, default: tuple[str, ...]) -> tuple[str, ...]:
    if isinstance(value, list):
        hints = tuple(str(item).strip().lower() for item in value if str(item).strip())
        return hints or default
    if isinstance(value, str) and value.strip():
        return tuple(part.strip().lower() for part in value.split(",") if part.strip()) or default
    return default


def _score_from_source_attribution_profile(profile: dict[str, object], image_path: Path) -> ExternalModelAnalysis:
    model_name = str(profile.get("name") or "Deepfake Lens source attribution baseline")
    prediction = predict_source_attribution(profile, image_path)
    if not prediction.available:
        return ExternalModelAnalysis(
            False,
            0,
            "unavailable",
            model_name,
            prediction.detail,
            limitations=prediction.limitations,
            source_unknown_reason=prediction.detail,
        )
    source = "" if prediction.unknown else prediction.source
    unknown_reason = prediction.detail if prediction.unknown else ""
    detail = f"{prediction.detail}; source={prediction.source}; ai_score={prediction.ai_score}."
    return ExternalModelAnalysis(
        True,
        prediction.ai_score,
        _confidence_for_score(prediction.ai_score),
        model_name,
        detail,
        limitations=prediction.limitations,
        source_attribution=source,
        source_confidence=prediction.confidence,
        source_scores=prediction.source_scores,
        source_top_matches=prediction.top_matches[:5],
        source_prototype_matches=prediction.prototype_matches[:5],
        source_unknown_reason=unknown_reason,
    )


def _score_from_pixel_detector_profile(profile: dict[str, object], image_path: Path) -> ExternalModelAnalysis:
    model_name = str(profile.get("name") or "Deepfake Lens local pixel detector MVP")
    prediction = predict_pixel_detector(profile, image_path)
    if not prediction.available:
        return ExternalModelAnalysis(
            False,
            0,
            "unavailable",
            model_name,
            prediction.detail,
            limitations=prediction.limitations,
        )
    return ExternalModelAnalysis(
        True,
        prediction.score,
        _confidence_for_score(prediction.score),
        model_name,
        prediction.detail,
        limitations=prediction.limitations,
        source_scores=prediction.probabilities,
    )


def _checkpoint_path(profile: dict[str, object], *, base_dir: Path) -> Path:
    raw = str(profile.get("checkpoint") or profile.get("path") or "")
    path = Path(raw)
    if path.is_absolute():
        return path
    profile_relative = base_dir / path
    return profile_relative


def _validation_image_path(path: Path) -> Path | None:
    if path.is_file():
        return path
    if not path.is_dir():
        return None
    supported = {".png", ".jpg", ".jpeg", ".webp"}
    for candidate in sorted(path.rglob("*")):
        if candidate.is_file() and candidate.suffix.lower() in supported:
            return candidate
    return None


def _preprocess_image(image_path: Path, profile: dict[str, object]):
    image_module = importlib.import_module("PIL.Image")
    np = importlib.import_module("numpy")
    input_size = _profile_int(profile, "input_size", 224)
    resize_size = _profile_int(profile, "resize_size", input_size)
    with image_module.open(image_path) as opened:
        image = opened.convert("RGB")
        image = image.resize((resize_size, resize_size))
        if bool(profile.get("center_crop")) and resize_size > input_size:
            offset = max(0, (resize_size - input_size) // 2)
            image = image.crop((offset, offset, offset + input_size, offset + input_size))
        elif image.size != (input_size, input_size):
            image = image.resize((input_size, input_size))
    array = np.asarray(image).astype("float32") / 255.0
    mean = np.asarray(profile.get("mean", [0.485, 0.456, 0.406]), dtype="float32").reshape(1, 1, 3)
    std = np.asarray(profile.get("std", [0.229, 0.224, 0.225]), dtype="float32").reshape(1, 1, 3)
    array = (array - mean) / std
    return array.transpose(2, 0, 1)[None, ...]


def _run_onnx(checkpoint: Path, array, profile: dict[str, object]) -> list[float]:
    ort = importlib.import_module("onnxruntime")
    cache_key = str(checkpoint.resolve())
    cached = _ONNX_SESSION_CACHE.get(cache_key)
    if cached is None:
        session = ort.InferenceSession(str(checkpoint), providers=["CPUExecutionProvider"])
        if not isinstance(session, _OnnxSession):
            raise TypeError("onnxruntime session does not expose run")
        input_name = str(profile.get("input_name") or session.get_inputs()[0].name)
        cached = (session, input_name)
        _ONNX_SESSION_CACHE[cache_key] = cached
    session, input_name = cached
    outputs = session.run(None, {input_name: array})
    return _flatten_outputs(outputs[0])


def _run_torchscript(checkpoint: Path, array) -> list[float]:
    torch = importlib.import_module("torch")
    model = torch.jit.load(str(checkpoint), map_location="cpu")
    model.eval()
    with torch.no_grad():
        output = model(torch.from_numpy(array))
    if isinstance(output, (tuple, list)):
        output = output[0]
    return _flatten_outputs(output.detach().cpu().numpy())


def _flatten_outputs(value) -> list[float]:
    try:
        return [float(item) for item in value.reshape(-1).tolist()]
    except AttributeError:
        if isinstance(value, (list, tuple)):
            return [float(item) for item in value]
        return [float(value)]


def _score_from_outputs(values: list[float], profile: dict[str, object]) -> int:
    return _required_int(_payload_from_runtime_outputs(values, profile)["score"])


def _payload_from_runtime_outputs(values: list[float], profile: dict[str, object]) -> dict[str, object]:
    if not values:
        return {"score": 0, "source_scores": {}, "source_attribution": "", "source_confidence": None}
    probabilities = _probabilities_from_outputs(values, profile)
    positive_indices = _index_list(profile.get("positive_indices"), len(probabilities))
    if positive_indices:
        score_value = sum(probabilities[index] for index in positive_indices)
    else:
        index = _profile_int(profile, "score_index", 1 if len(values) > 1 else 0)
        index = max(0, min(index, len(values) - 1))
        score_value = probabilities[index]
    labels = _output_labels(profile, len(probabilities))
    source_scores = {labels[index]: float(probabilities[index]) for index in range(len(probabilities))} if labels else {}
    attribution = ""
    source_confidence = None
    if labels:
        top_index = max(range(len(probabilities)), key=lambda item: probabilities[item])
        negative_indices = set(_index_list(profile.get("negative_indices"), len(probabilities)))
        top_label = labels[top_index]
        source_confidence = float(probabilities[top_index])
        if top_index not in negative_indices and not _is_negative_label(top_label):
            attribution = top_label
    return {
        "score": _normalize_score(score_value) or 0,
        "source_scores": source_scores,
        "source_attribution": attribution,
        "source_confidence": source_confidence,
    }


def _probabilities_from_outputs(values: list[float], profile: dict[str, object]) -> list[float]:
    index = _profile_int(profile, "score_index", 1 if len(values) > 1 else 0)
    index = max(0, min(index, len(values) - 1))
    activation = str(profile.get("score_activation") or ("softmax" if len(values) > 1 else "sigmoid")).lower()
    if activation == "softmax" and len(values) > 1:
        shifted = [value - max(values) for value in values]
        exps = [math.exp(max(-80.0, min(80.0, value))) for value in shifted]
        total = max(1e-12, sum(exps))
        return [value / total for value in exps]
    elif activation == "sigmoid":
        return [1.0 / (1.0 + math.exp(-max(-80.0, min(80.0, value)))) for value in values]
    return [float(value) for value in values]


def _index_list(value: object, length: int) -> list[int]:
    if not isinstance(value, list):
        return []
    indices = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            continue
        index = int(item)
        if 0 <= index < length and index not in indices:
            indices.append(index)
    return indices


def _output_labels(profile: dict[str, object], length: int) -> list[str]:
    labels = profile.get("output_labels")
    if isinstance(labels, list) and len(labels) == length and all(isinstance(label, str) for label in labels):
        return [str(label) for label in labels]
    return []


def _is_negative_label(label: str) -> bool:
    normalized = label.lower().replace("-", "_").replace(" ", "_")
    return normalized in {"real", "camera", "human", "natural", "authentic"}


def _score_from_score_map(profile: dict[str, object], image_path: Path) -> int | None:
    score_map = profile.get("score_map")
    if not isinstance(score_map, dict):
        return None
    candidates = [str(image_path), image_path.name]
    try:
        candidates.append(str(image_path.resolve()))
    except OSError:
        pass
    for key in candidates:
        if key in score_map:
            value = score_map[key]
            if isinstance(value, dict):
                return _normalize_score(_first_present(value.get("score"), value.get("fake_score"), value.get("probability")))
            return _normalize_score(value)
    return None


def _payload_from_score_map(profile: dict[str, object], image_path: Path) -> dict[str, object] | None:
    score_map = profile.get("score_map")
    if not isinstance(score_map, dict):
        return None
    candidates = [str(image_path), image_path.name]
    try:
        candidates.append(str(image_path.resolve()))
    except OSError:
        pass
    for key in candidates:
        value = score_map.get(key)
        if isinstance(value, dict):
            return value
    return None


def _score_from_sidecar(profile: dict[str, object], image_path: Path) -> int | None:
    if profile.get("type") not in {"score-sidecar-v1", "deepfake-lens-portable-threshold-v1"}:
        return None
    sidecars = [
        image_path.with_suffix(image_path.suffix + ".model.json"),
        image_path.with_suffix(".model.json"),
        image_path.parent / (image_path.name + ".model.json"),
    ]
    for sidecar in sidecars:
        if not sidecar.exists():
            continue
        try:
            payload = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for key in ("score", "fake_score", "probability", "confidence"):
            if key in payload:
                return _normalize_score(payload[key])
    return None


def _analysis_from_payload(payload: dict[str, object], model_name: str, detail: str) -> ExternalModelAnalysis:
    if payload.get("available") is False:
        return ExternalModelAnalysis(
            False,
            0,
            "unavailable",
            str(payload.get("model") or model_name),
            str(payload.get("detail") or "adapter reported unavailable"),
            limitations=_string_list(payload.get("limitations")),
            failure_code=str(payload.get("failure_code") or "adapter_unavailable"),
            claim_ceiling=str(payload.get("claim_ceiling") or "unsupported"),
        )
    score = _normalize_score(_first_present(payload.get("score"), payload.get("fake_score"), payload.get("probability"), payload.get("confidence")))
    if score is None and isinstance(payload.get("is_fake"), bool):
        score = 90 if payload["is_fake"] else 10
    if score is None:
        return ExternalModelAnalysis(False, 0, "unavailable", model_name, "adapter payload did not contain a numeric score", failure_code="malformed_output")
    source_scores = payload.get("source_scores") if isinstance(payload.get("source_scores"), dict) else payload.get("scores")
    return ExternalModelAnalysis(
        True,
        score,
        _confidence_for_score(score),
        str(payload.get("model") or model_name),
        f"{detail}: score={score}.",
        source_attribution=str(payload.get("source") or payload.get("source_attribution") or ""),
        source_confidence=_optional_float(_first_present(payload.get("source_confidence"), payload.get("confidence"))),
        source_scores=_float_mapping(source_scores),
    )


def _external_payload_from_outputs(output_json: Path, output_csv: Path, output_dir: Path, stdout: str) -> dict[str, object] | None:
    for candidate in [output_json, *sorted(output_dir.glob("*.json"))]:
        if candidate.exists():
            try:
                payload = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(payload, dict):
                return payload
            if isinstance(payload, list) and payload and isinstance(payload[0], dict):
                return payload[0]
    for candidate in [output_csv, *sorted(output_dir.glob("*.csv"))]:
        if candidate.exists():
            row = _first_csv_row(candidate)
            if row:
                return row
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError:
        return None
    if isinstance(payload, dict):
        return payload
    if isinstance(payload, list) and payload and isinstance(payload[0], dict):
        return payload[0]
    return None


def _first_csv_row(path: Path) -> dict[str, object] | None:
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                return dict(row)
    except OSError:
        return None
    return None


def _normalize_score(value: object) -> int | None:
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if 0 <= number <= 1:
        number *= 100
    return max(0, min(100, int(round(number))))


def _confidence_for_score(score: int) -> str:
    if score >= 80:
        return "high"
    if score >= 50:
        return "medium"
    return "low"


def _optional_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        return _required_float(value)
    except (TypeError, ValueError):
        return None


def _first_present(*values: object) -> object:
    for value in values:
        if value is not None and value != "":
            return value
    return None


def _shell_quote(value: Path | str) -> str:
    return shlex.quote(str(value))
