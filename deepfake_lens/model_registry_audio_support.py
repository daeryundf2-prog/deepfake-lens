from __future__ import annotations

from typing import Protocol


class AudioCandidate(Protocol):
    @property
    def key(self) -> str: ...

    @property
    def source_url(self) -> str: ...


def audio_runtime_profile_contract(candidate: AudioCandidate, runtime: str) -> dict[str, object]:
    return {
        "version": "audio-runtime-profile-contract-v1",
        "candidate_key": candidate.key,
        "claim_ceiling": "L2 benchmark comparison only until license, checksum, profile-check, calibration, and held-out audio benchmark evidence are recorded",
        "fail_closed": True,
        "fail_closed_code": "optional_dependency_missing",
        "input_format": {
            "media": "audio",
            "supported_extensions": [".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus"],
            "preferred_sample_rate": 16000,
            "channels": "mono_or_stereo",
            "runtime": runtime,
            "segmentation": {
                "strategy": "bounded_audio_segment_sampling",
                "default_segment_seconds": 4.0,
                "record_required": True,
            },
        },
        "output_schema": {
            "required_fields": [
                "available",
                "score",
                "confidence",
                "detail",
                "limitations",
                "failure_code",
                "label",
                "sample_rate",
                "duration_seconds",
            ],
            "optional_fields": [
                "raw_predictions",
                "top_segments",
                "codec",
                "evidence_class",
                "taxonomy",
            ],
        },
        "taxonomy": [
            "generated_speech",
            "voice_conversion",
            "replay_spoof",
            "edited_transcoded",
            "unsupported",
            "bonafide_or_inconclusive",
        ],
    }


def audio_runtime_profile_readiness(candidate: AudioCandidate, runtime: str, checkpoint_path: str) -> dict[str, object]:
    return {
        "status": "scaffold_only",
        "fail_closed": True,
        "candidate_key": candidate.key,
        "runtime": runtime,
        "checkpoint_path": checkpoint_path,
        "required_evidence": required_audio_adapter_evidence(candidate, runtime),
        "fail_closed_checks": audio_fail_closed_checks(runtime),
        "claim_policy": "Do not use this audio profile for AI/audio/source claims until held-out audio calibration, codec/replay robustness, and command/profile validation artifacts exist.",
    }


def required_audio_adapter_evidence(candidate: AudioCandidate, runtime: str) -> list[str]:
    evidence = [
        f"official source URL reviewed: {candidate.source_url}",
        "upstream license and checkpoint terms recorded",
        "local model cache, checkpoint, or trusted command path recorded",
        "checkpoint SHA-256 recorded when a checkpoint is used",
        "audio profile probe saved on a known benign and known synthetic sample",
        "held-out ASVspoof/MLAAD/WaveFake/RADAR-style evaluation saved",
        "threshold calibration saved with false-positive target and EER/minDCF when available",
        "per-codec, per-language, per-generator, and replay/channel drift notes recorded",
    ]
    if runtime in {"hf-audio-classification", "huggingface-audio-classification", "transformers-audio-classification"}:
        evidence.extend(
            [
                "transformers/torch/audio backend import verified locally",
                "model_id is cached locally or points to a local directory",
                "spoof/bonafide label mapping verified from model card and probe output",
            ]
        )
    else:
        evidence.append("allow_external_command remains false unless the local command and repo are trusted")
    if candidate.key == "audioseal-watermark":
        evidence.append("watermark family, detector version, and message/segment output interpretation are recorded")
    if candidate.key == "havic-cvpr-2026":
        evidence.append("audio and visual streams are aligned and multimodal output is mapped into lane-specific evidence")
    if candidate.key.startswith("deepfense-"):
        evidence.append("DeepFense CLI version, downloaded model id, and generated config are saved")
    return evidence


def audio_fail_closed_checks(runtime: str) -> list[str]:
    checks = [
        "missing audio file returns available=false or a report item with explicit error",
        "profile validation reports unavailable instead of a guessed score",
        "label mappings are not guessed when model output labels are unrecognized",
    ]
    if runtime in {"hf-audio-classification", "huggingface-audio-classification", "transformers-audio-classification"}:
        checks.extend(
            [
                "missing transformers/torch returns available=false",
                "uncached model with local_files_only=true returns available=false",
            ]
        )
    else:
        checks.insert(0, "allow_external_command=false blocks command execution by default")
        checks.append("empty or missing external_command returns available=false")
    return checks
