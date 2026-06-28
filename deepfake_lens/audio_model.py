from __future__ import annotations

import json
import shlex
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Mapping, Sequence


AUDIO_MODEL_VERSION = "audio-artifact-heuristic-v1"
AUDIO_MODEL_NAME = "local-audio-artifact-heuristic-v1"
AUDIO_MODEL_ANALYSIS_VERSION = "deepfake-lens-audio-model-analysis-v1"


@dataclass(frozen=True)
class AudioModelAnalysis:
    available: bool
    score: int
    confidence: str
    label: str = ""
    model: str = ""
    source: str = ""
    detail: str = ""
    raw: dict[str, object] = field(default_factory=dict)
    limitations: list[str] = field(default_factory=list)
    error: str = ""
    failure_code: str = ""
    claim_ceiling: str = "sample-only"
    version: str = AUDIO_MODEL_ANALYSIS_VERSION

    def to_json(self) -> dict[str, object]:
        return asdict(self)


def analyze_audio_model(audio_path: Path | str, model_path: Path | str | None = None) -> AudioModelAnalysis | None:
    path = Path(audio_path)
    profile = _load_model_profile(model_path)
    if profile is None and model_path:
        return _model_unavailable(
            "audio model profile is not readable",
            source="profile",
            model=str(model_path),
            failure_code="profile_unreadable",
        )

    sidecar = _load_sidecar_result(path)
    if sidecar is not None:
        return _analysis_from_payload(
            sidecar,
            source="sidecar",
            model=str((profile or {}).get("name") or sidecar.get("model") or "audio-sidecar-model"),
            limitations=_profile_limitations(profile),
        )

    if profile is None:
        return None

    profile_type = str(profile.get("type") or "deepfake-lens-audio-model-v1")
    if profile_type in {"deepfake-lens-audio-model-v1", "audio-model-profile-v1"}:
        if "score_map" in profile:
            mapped = _score_from_map(path, profile.get("score_map"))
            if mapped is not None:
                return _analysis_from_payload(
                    mapped,
                    source="score_map",
                    model=str(profile.get("name") or "audio-score-map-model"),
                    limitations=_profile_limitations(profile),
                )
        if "external_command" in profile or "command" in profile:
            return _run_external_audio_model(path, profile)
        checkpoint = profile.get("checkpoint") or profile.get("model_id") or profile.get("hf_model_id")
        if checkpoint:
            return _run_hf_audio_classifier(path, profile)
        return _model_unavailable(
            "no sidecar, score_map, external_command, or checkpoint was configured for this audio model profile",
            source="profile",
            model=str(profile.get("name") or model_path or "audio-model-profile"),
            limitations=_profile_limitations(profile),
            failure_code="profile_not_configured",
        )

    if profile_type in {"hf-audio-classification", "huggingface-audio-classification", "transformers-audio-classification"}:
        return _run_hf_audio_classifier(path, profile)
    if profile_type in {"external-command", "external-audio-command"}:
        return _run_external_audio_model(path, profile)
    return _model_unavailable(
        f"unsupported audio model profile type: {profile_type}",
        source="profile",
        model=str(profile.get("name") or model_path or "audio-model-profile"),
        limitations=_profile_limitations(profile),
        failure_code="profile_unsupported",
    )


def score_audio_features(features: Mapping[str, object]) -> dict[str, object]:
    feature_payload = _feature_payload(features)
    if not bool(feature_payload.get("available")):
        return _unavailable_result(str(feature_payload.get("error") or "audio features are unavailable"))

    duration = _optional_float(feature_payload.get("duration_seconds"))
    rms = _optional_float(feature_payload.get("rms"))
    peak = _optional_float(feature_payload.get("peak"))
    clipping_ratio = _optional_float(feature_payload.get("clipping_ratio"))
    silence_ratio = _optional_float(feature_payload.get("silence_ratio"))
    zero_crossing_rate = _optional_float(feature_payload.get("zero_crossing_rate"))
    if duration is None or rms is None or peak is None or clipping_ratio is None or silence_ratio is None or zero_crossing_rate is None:
        return _unavailable_result("required audio feature values are missing")

    score = 0
    signals: list[str] = []
    if duration < 0.25:
        signals.append("audio is too short for stable artifact scoring")
    if clipping_ratio >= 0.05:
        score = max(score, 76)
        signals.append("heavy clipping is present across the waveform")
    elif clipping_ratio >= 0.01:
        score = max(score, 68)
        signals.append("noticeable clipping is present across the waveform")
    if silence_ratio >= 0.95 and duration >= 1.0:
        score = max(score, 48)
        signals.append("most frames are silent")
    elif silence_ratio >= 0.80 and rms <= 0.02 and duration >= 1.0:
        score = max(score, 54)
        signals.append("long low-energy regions dominate the file")
    if peak >= 0.98 and rms <= 0.03 and clipping_ratio < 0.001:
        score = max(score, 52)
        signals.append("isolated peaks stand far above the average energy")
    if zero_crossing_rate <= 0.003 and rms >= 0.04 and duration >= 1.0:
        score = max(score, 55)
        signals.append("non-silent audio has unusually few sign changes")
    elif zero_crossing_rate >= 0.35 and rms >= 0.02:
        score = max(score, 57)
        signals.append("high zero-crossing activity suggests noisy or harsh content")
    if 0.001 <= rms <= 0.008 and peak >= 0.25 and duration >= 2.0:
        score = max(score, 50)
        signals.append("very low average energy with stronger transients needs review")

    confidence = "low"
    if score >= 68:
        confidence = "medium"
    if score >= 75 and len(signals) >= 2:
        confidence = "high"
    return {
        "version": AUDIO_MODEL_VERSION,
        "model": AUDIO_MODEL_NAME,
        "available": True,
        "score": score,
        "confidence": confidence if score else "low",
        "signals": signals,
        "feature_source": str(feature_payload.get("version") or ""),
        "limitations": [
            "This is a lightweight artifact heuristic over basic WAV statistics, not a trained deepfake-audio detector.",
            "Speech content, codec history, background noise, microphone quality, and post-processing can dominate these metrics.",
            "Use this result as triage context alongside metadata, provenance, video, and manual listening review.",
        ],
    }


def _load_model_profile(model_path: Path | str | None) -> dict[str, object] | None:
    if model_path is None:
        return None
    try:
        payload = json.loads(Path(model_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _load_sidecar_result(audio_path: Path) -> dict[str, object] | None:
    for candidate in (
        audio_path.with_suffix(audio_path.suffix + ".audio-model.json"),
        audio_path.with_suffix(".audio-model.json"),
        audio_path.parent / f"{audio_path.stem}.audio-model.json",
    ):
        if not candidate.exists():
            continue
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {
                "available": False,
                "score": 0,
                "label": "unavailable",
                "detail": f"audio model sidecar could not be read: {candidate}",
                "error": "invalid sidecar json",
            }
        if isinstance(payload, dict):
            return {**payload, "sidecar_path": str(candidate)}
    return None


def _score_from_map(audio_path: Path, score_map: object) -> dict[str, object] | None:
    if not isinstance(score_map, Mapping):
        return None
    keys = (str(audio_path), audio_path.name, audio_path.stem)
    for key in keys:
        if key in score_map:
            value = score_map[key]
            if isinstance(value, Mapping):
                return dict(value)
            return {"score": value, "label": "mapped"}
    return None


def _analysis_from_payload(
    payload: Mapping[str, object],
    *,
    source: str,
    model: str,
    limitations: list[str] | None = None,
) -> AudioModelAnalysis:
    available = bool(payload.get("available", True))
    score = _score_from_payload(payload)
    label = str(payload.get("label") or payload.get("predicted_label") or payload.get("prediction") or "")
    if label.lower() in {"bonafide", "bona_fide", "bona-fide", "real", "human"} and "score" not in payload:
        score = min(score, 20)
    confidence = str(payload.get("confidence") or _confidence_for_score(score))
    detail = str(payload.get("detail") or payload.get("explanation") or "")
    if not detail:
        detail = f"{source} audio model result label={label or 'unknown'} score={score}"
    failure_code = str(payload.get("failure_code") or ("" if available else "audio_model_unavailable"))
    claim_ceiling = str(payload.get("claim_ceiling") or ("sample-only" if available else "unsupported"))
    return AudioModelAnalysis(
        available=available,
        score=score if available else 0,
        confidence=confidence if available else "unavailable",
        label=label,
        model=model,
        source=source,
        detail=detail,
        raw=dict(payload),
        limitations=limitations or [],
        error=str(payload.get("error") or ""),
        failure_code=failure_code,
        claim_ceiling=claim_ceiling,
    )


def _run_external_audio_model(audio_path: Path, profile: Mapping[str, object]) -> AudioModelAnalysis:
    if not bool(profile.get("allow_external_command")):
        return _model_unavailable(
            "external audio model commands are disabled in this profile",
            source="external_command",
            model=str(profile.get("name") or "external-audio-model"),
            limitations=_profile_limitations(profile),
            failure_code="external_command_disabled",
        )
    command_template = profile.get("external_command") or profile.get("command")
    command = _command_to_list(command_template)
    if not command:
        return _model_unavailable(
            "external audio model command is empty",
            source="external_command",
            model=str(profile.get("name") or "external-audio-model"),
            limitations=_profile_limitations(profile),
            failure_code="external_command_missing",
        )
    executable = command[0]
    if shutil.which(executable) is None and not Path(executable).exists():
        return _model_unavailable(
            f"external audio model executable not found: {executable}",
            source="external_command",
            model=str(profile.get("name") or "external-audio-model"),
            limitations=_profile_limitations(profile),
            failure_code="external_command_missing",
        )
    timeout = _optional_float(profile.get("timeout_seconds")) or 120.0
    with tempfile.NamedTemporaryFile("w+", suffix=".json", delete=True) as output:
        substitutions = {
            "audio": str(audio_path),
            "path": str(audio_path),
            "output_json": output.name,
            "checkpoint": str(profile.get("checkpoint") or profile.get("model_id") or ""),
        }
        resolved = [part.format(**substitutions) for part in command]
        try:
            completed = subprocess.run(resolved, text=True, capture_output=True, timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return _model_unavailable(
                f"external audio model failed: {exc}",
                source="external_command",
                model=str(profile.get("name") or "external-audio-model"),
                limitations=_profile_limitations(profile),
                failure_code="external_command_runtime_error",
            )
        payload: object = None
        output.seek(0)
        text = output.read().strip() or completed.stdout.strip()
        if text:
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                payload = {"score": 0, "label": "unknown", "detail": text[:500]}
        if completed.returncode != 0:
            return _model_unavailable(
                completed.stderr.strip() or f"external audio model exited with {completed.returncode}",
                source="external_command",
                model=str(profile.get("name") or "external-audio-model"),
                limitations=_profile_limitations(profile),
                failure_code="external_command_runtime_error",
            )
        if isinstance(payload, list) and payload:
            payload = payload[0]
        if not isinstance(payload, Mapping):
            payload = {"score": 0, "label": "unknown", "detail": "external command returned no JSON payload"}
        return _analysis_from_payload(
            payload,
            source="external_command",
            model=str(profile.get("name") or "external-audio-model"),
            limitations=_profile_limitations(profile),
        )


def _run_hf_audio_classifier(audio_path: Path, profile: Mapping[str, object]) -> AudioModelAnalysis:
    model_id = str(profile.get("model_id") or profile.get("hf_model_id") or profile.get("checkpoint") or "")
    if not model_id:
        return _model_unavailable(
            "Hugging Face audio classifier profile is missing model_id/checkpoint",
            source="hf_audio_classification",
            model=str(profile.get("name") or "hf-audio-classifier"),
            limitations=_profile_limitations(profile),
            failure_code="profile_not_configured",
        )
    try:
        from transformers import pipeline  # type: ignore
    except Exception as exc:  # pragma: no cover - optional dependency
        return _model_unavailable(
            f"transformers is not available: {exc}",
            source="hf_audio_classification",
            model=model_id,
            limitations=_profile_limitations(profile),
            failure_code="optional_dependency_missing",
        )
    try:
        classifier = pipeline(
            "audio-classification",
            model=model_id,
            top_k=None,
            trust_remote_code=bool(profile.get("trust_remote_code", False)),
            model_kwargs={"local_files_only": bool(profile.get("local_files_only", True))},
        )
        predictions = classifier(str(audio_path))
    except Exception as exc:  # pragma: no cover - optional dependency/runtime
        return _model_unavailable(
            f"Hugging Face audio classifier failed: {exc}",
            source="hf_audio_classification",
            model=model_id,
            limitations=_profile_limitations(profile),
            failure_code="optional_dependency_missing",
        )
    payload = _payload_from_hf_predictions(predictions)
    return _analysis_from_payload(
        payload,
        source="hf_audio_classification",
        model=model_id,
        limitations=_profile_limitations(profile),
    )


def _payload_from_hf_predictions(predictions: object) -> dict[str, object]:
    rows = predictions if isinstance(predictions, list) else [predictions]
    if rows and isinstance(rows[0], list):
        rows = rows[0]
    normalized = [row for row in rows if isinstance(row, Mapping)]
    if not normalized:
        return {"available": False, "score": 0, "label": "unknown", "detail": "classifier returned no labels"}
    best = max(normalized, key=lambda row: _optional_float(row.get("score")) or 0.0)
    spoof = _spoof_probability(normalized)
    score = int(round(spoof * 100))
    label = str(best.get("label") or "")
    return {
        "score": score,
        "label": label,
        "confidence": _confidence_for_score(score),
        "detail": f"Hugging Face audio-classification top_label={label} spoof_probability={spoof:.3f}",
        "raw_predictions": normalized,
    }


def _spoof_probability(rows: Sequence[Mapping[str, object]]) -> float:
    spoof_scores = []
    bonafide_scores = []
    for row in rows:
        label = str(row.get("label") or "").lower()
        value = _optional_float(row.get("score")) or 0.0
        if any(token in label for token in ("spoof", "fake", "deepfake", "synthetic", "ai")):
            spoof_scores.append(value)
        if any(token in label for token in ("bonafide", "bona", "real", "human", "genuine")):
            bonafide_scores.append(value)
    if spoof_scores:
        return max(spoof_scores)
    if bonafide_scores:
        return max(0.0, 1.0 - max(bonafide_scores))
    return _optional_float(rows[0].get("score")) or 0.0


def _score_from_payload(payload: Mapping[str, object]) -> int:
    explicit = _optional_float(payload.get("score"))
    if explicit is not None:
        return _clamp_score(explicit * 100 if 0.0 <= explicit <= 1.0 else explicit)
    raw_scores = payload.get("raw_scores")
    if isinstance(raw_scores, Mapping):
        return _clamp_score(_spoof_probability([{"label": key, "score": value} for key, value in raw_scores.items()]) * 100)
    return 0


def _command_to_list(command: object) -> list[str]:
    if isinstance(command, str):
        return shlex.split(command)
    if isinstance(command, Sequence):
        return [str(part) for part in command]
    return []


def _profile_limitations(profile: Mapping[str, object] | None) -> list[str]:
    limitations = []
    limitation_rows = profile.get("limitations") if profile else None
    if isinstance(limitation_rows, list):
        limitations.extend(str(item) for item in limitation_rows)
    limitations.append("Audio model claims require calibration on held-out ASVspoof/MLAAD/WaveFake-style audio before production use.")
    return limitations


def _model_unavailable(
    detail: str,
    *,
    source: str,
    model: str,
    limitations: list[str] | None = None,
    failure_code: str = "audio_model_unavailable",
) -> AudioModelAnalysis:
    return AudioModelAnalysis(
        available=False,
        score=0,
        confidence="unavailable",
        label="unavailable",
        model=model,
        source=source,
        detail=detail,
        limitations=limitations or ["Audio model scoring is unavailable."],
        error=detail,
        failure_code=failure_code,
        claim_ceiling="unsupported",
    )


def _confidence_for_score(score: int) -> str:
    if score >= 82:
        return "high"
    if score >= 60:
        return "medium"
    if score > 0:
        return "low"
    return "low"


def _clamp_score(value: float) -> int:
    return max(0, min(100, int(round(value))))


def _feature_payload(payload: Mapping[str, object]) -> Mapping[str, object]:
    features = payload.get("features")
    if isinstance(features, Mapping):
        return features
    return payload


def _unavailable_result(error: str) -> dict[str, object]:
    return {
        "version": AUDIO_MODEL_VERSION,
        "model": AUDIO_MODEL_NAME,
        "available": False,
        "score": 0,
        "confidence": "unavailable",
        "failure_code": "audio_features_unavailable",
        "claim_ceiling": "unsupported",
        "signals": [],
        "error": error,
        "limitations": ["Audio model scoring requires an available WAV feature payload."],
    }


def _optional_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None
