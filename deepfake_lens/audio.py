from __future__ import annotations

import json
import math
import re
import shutil
import struct
import subprocess
import wave
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from .audio_model import AudioModelAnalysis, analyze_audio_model
from .audio_summary import AUDIO_TRIAGE_SCOPE, build_audio_report_summary
from .json_types import float_value, int_value, object_items, object_value, string_list


SUPPORTED_AUDIO_EXTENSIONS = {".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus"}
SUPPORTED_VIDEO_AUDIO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}
AUDIO_ANALYSIS_VERSION = "deepfake-lens-audio-analysis-v1"
AUDIO_REPORT_VERSION = "deepfake-lens-audio-report-v1"
DEFAULT_AUDIO_SAMPLE_RATE = 16_000
DEFAULT_AUDIO_SEGMENT_SECONDS = 4.0
DEFAULT_AUDIO_OVERLAP_SECONDS = 0.0
DEFAULT_MAX_ANALYSIS_SECONDS = 120.0
AUDIO_TAXONOMY_CLASSES = [
    "generated_speech",
    "voice_conversion",
    "replay_spoof",
    "edited_transcoded",
    "unsupported",
    "bonafide_or_inconclusive",
]


@dataclass(frozen=True)
class AudioSignalFeatures:
    available: bool
    score: int
    confidence: str
    duration_seconds: float
    analyzed_duration_seconds: float
    sample_rate: int
    channels: int
    sample_width_bytes: int
    frame_count: int
    analyzed_frame_count: int
    rms: float
    peak: float
    clipping_ratio: float
    silence_ratio: float
    zero_crossing_rate: float
    segment_count: int
    top_segments: list[dict[str, object]] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    error: str = ""

    def to_json(self) -> dict[str, object]:
        return asdict(self)


def discover_audio(root: Path | str, *, recursive: bool = True) -> list[Path]:
    root_path = Path(root)
    if root_path.is_file():
        return [root_path] if root_path.suffix.lower() in SUPPORTED_AUDIO_EXTENSIONS else []
    iterator: Iterable[Path] = root_path.rglob("*") if recursive else root_path.iterdir()
    return [path for path in iterator if path.is_file() and path.suffix.lower() in SUPPORTED_AUDIO_EXTENSIONS]


def build_audio_metadata(path: Path | str, *, timeout_seconds: float = 20.0) -> dict[str, object]:
    audio_path = Path(path)
    if shutil.which("ffprobe") is None:
        return {
            "version": "audio-metadata-ffprobe-v1",
            "available": False,
            "status": "not_available",
            "path": str(audio_path),
            "error": "ffprobe not found",
            "format": {},
            "streams": [],
            "tags": {},
        }
    command = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(audio_path),
    ]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout_seconds, check=False)
    except subprocess.TimeoutExpired:
        return {
            "version": "audio-metadata-ffprobe-v1",
            "available": False,
            "status": "timeout",
            "path": str(audio_path),
            "error": f"ffprobe timed out after {timeout_seconds}s",
            "format": {},
            "streams": [],
            "tags": {},
        }
    if completed.returncode != 0:
        return {
            "version": "audio-metadata-ffprobe-v1",
            "available": False,
            "status": "error",
            "path": str(audio_path),
            "error": completed.stderr.strip()[:500],
            "format": {},
            "streams": [],
            "tags": {},
        }
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        return {
            "version": "audio-metadata-ffprobe-v1",
            "available": False,
            "status": "error",
            "path": str(audio_path),
            "error": f"ffprobe emitted invalid JSON: {exc}",
            "format": {},
            "streams": [],
            "tags": {},
        }
    streams = [stream for stream in payload.get("streams", []) if isinstance(stream, dict)]
    audio_streams = [stream for stream in streams if str(stream.get("codec_type") or "") == "audio"]
    fmt = payload.get("format") if isinstance(payload.get("format"), dict) else {}
    return {
        "version": "audio-metadata-ffprobe-v1",
        "available": True,
        "status": "ok",
        "path": str(audio_path),
        "format": fmt,
        "streams": audio_streams,
        "tags": _metadata_tags(fmt, audio_streams),
        "duration_seconds": _optional_float(fmt.get("duration")) or _first_stream_float(audio_streams, "duration"),
        "sample_rate": _first_stream_int(audio_streams, "sample_rate"),
        "channels": _first_stream_int(audio_streams, "channels"),
        "codec_name": str(audio_streams[0].get("codec_name") or "") if audio_streams else "",
        "bit_rate": _optional_int(fmt.get("bit_rate")) or _first_stream_int(audio_streams, "bit_rate"),
    }


def extract_video_audio(
    video_path: Path | str,
    out_wav: Path | str,
    *,
    sample_rate: int = DEFAULT_AUDIO_SAMPLE_RATE,
    channels: int = 1,
    timeout_seconds: float = 120.0,
    overwrite: bool = True,
) -> dict[str, object]:
    source = Path(video_path)
    output = Path(out_wav)
    if shutil.which("ffmpeg") is None:
        return {
            "version": "video-audio-extract-v1",
            "available": False,
            "status": "not_available",
            "source": str(source),
            "out": str(output),
            "error": "ffmpeg not found",
        }
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        *([] if not overwrite else ["-y"]),
        "-i",
        str(source),
        "-vn",
        "-ac",
        str(max(1, int(channels))),
        "-ar",
        str(max(8000, int(sample_rate))),
        str(output),
    ]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout_seconds, check=False)
    except subprocess.TimeoutExpired:
        return {
            "version": "video-audio-extract-v1",
            "available": False,
            "status": "timeout",
            "source": str(source),
            "out": str(output),
            "error": f"ffmpeg timed out after {timeout_seconds}s",
            "command": command,
        }
    return {
        "version": "video-audio-extract-v1",
        "available": completed.returncode == 0 and output.exists(),
        "status": "ok" if completed.returncode == 0 and output.exists() else "error",
        "source": str(source),
        "out": str(output),
        "size_bytes": _safe_size(output),
        "sample_rate": max(8000, int(sample_rate)),
        "channels": max(1, int(channels)),
        "command": command,
        "stderr": completed.stderr.strip()[:500],
    }


def analyze_audio_signal(
    path: Path | str,
    *,
    segment_seconds: float = DEFAULT_AUDIO_SEGMENT_SECONDS,
    overlap_seconds: float = DEFAULT_AUDIO_OVERLAP_SECONDS,
    max_analysis_seconds: float = DEFAULT_MAX_ANALYSIS_SECONDS,
) -> AudioSignalFeatures:
    audio_path = Path(path)
    try:
        with wave.open(str(audio_path), "rb") as handle:
            channels = handle.getnchannels()
            sample_width = handle.getsampwidth()
            sample_rate = handle.getframerate()
            frame_count = handle.getnframes()
            duration = frame_count / sample_rate if sample_rate else 0.0
            max_frames = min(frame_count, int(max(0.1, max_analysis_seconds) * sample_rate)) if sample_rate else frame_count
            raw = handle.readframes(max_frames)
    except (OSError, wave.Error) as exc:
        return AudioSignalFeatures(
            available=False,
            score=0,
            confidence="unavailable",
            duration_seconds=0.0,
            analyzed_duration_seconds=0.0,
            sample_rate=0,
            channels=0,
            sample_width_bytes=0,
            frame_count=0,
            analyzed_frame_count=0,
            rms=0.0,
            peak=0.0,
            clipping_ratio=0.0,
            silence_ratio=0.0,
            zero_crossing_rate=0.0,
            segment_count=0,
            limitations=["Only PCM WAV signal features are available without optional audio decoders."],
            error=str(exc),
        )
    samples = _pcm_to_mono(raw, channels=max(1, channels), sample_width=sample_width)
    global_features = _feature_summary(samples)
    top_segments = _segment_features(
        samples,
        sample_rate=sample_rate,
        segment_seconds=segment_seconds,
        overlap_seconds=overlap_seconds,
    )
    score = max([int_value(row.get("score")) for row in top_segments] + [_weak_signal_score(global_features)])
    limitations = [
        "Lightweight audio signal features are weak forensic context, not a standalone deepfake model.",
        "Non-WAV formats require ffmpeg extraction/transcoding before waveform features are available.",
    ]
    if frame_count > max_frames:
        limitations.append(f"Signal features analyzed the first {max_analysis_seconds:g}s rather than the full file.")
    return AudioSignalFeatures(
        available=True,
        score=score,
        confidence=_confidence_for_score(score),
        duration_seconds=round(duration, 6),
        analyzed_duration_seconds=round(len(samples) / sample_rate, 6) if sample_rate else 0.0,
        sample_rate=sample_rate,
        channels=channels,
        sample_width_bytes=sample_width,
        frame_count=frame_count,
        analyzed_frame_count=max_frames,
        rms=global_features["rms"],
        peak=global_features["peak"],
        clipping_ratio=global_features["clipping_ratio"],
        silence_ratio=global_features["silence_ratio"],
        zero_crossing_rate=global_features["zero_crossing_rate"],
        segment_count=len(top_segments),
        top_segments=top_segments[:10],
        limitations=limitations,
    )


def build_audio_analysis_report(
    target: Path | str,
    *,
    artifact_root: Path | str | None = None,
    extract_video_audio_tracks: bool = False,
    segment_seconds: float = DEFAULT_AUDIO_SEGMENT_SECONDS,
    overlap_seconds: float = DEFAULT_AUDIO_OVERLAP_SECONDS,
    max_analysis_seconds: float = DEFAULT_MAX_ANALYSIS_SECONDS,
    sample_rate: int = DEFAULT_AUDIO_SAMPLE_RATE,
    model_path: Path | str | None = None,
    threshold: int = 67,
) -> dict[str, object]:
    target_path = Path(target)
    artifact_path = Path(artifact_root) if artifact_root is not None else target_path.parent / "deepfake_lens_audio"
    audio_paths: list[Path] = []
    extract_results: list[dict[str, object]] = []
    if target_path.is_file() and target_path.suffix.lower() in SUPPORTED_AUDIO_EXTENSIONS:
        audio_paths.append(target_path)
    elif target_path.is_file() and target_path.suffix.lower() in SUPPORTED_VIDEO_AUDIO_EXTENSIONS and extract_video_audio_tracks:
        output = artifact_path / "audio-tracks" / f"{target_path.stem}.wav"
        result = extract_video_audio(target_path, output, sample_rate=sample_rate)
        extract_results.append(result)
        if result.get("available"):
            audio_paths.append(output)
    elif target_path.is_dir():
        audio_paths.extend(discover_audio(target_path, recursive=True))
        if extract_video_audio_tracks:
            for video_path in sorted(path for path in target_path.rglob("*") if path.is_file() and path.suffix.lower() in SUPPORTED_VIDEO_AUDIO_EXTENSIONS):
                output = artifact_path / "audio-tracks" / f"{_safe_stem(video_path.relative_to(target_path))}.wav"
                result = extract_video_audio(video_path, output, sample_rate=sample_rate)
                extract_results.append(result)
                if result.get("available"):
                    audio_paths.append(output)
    rows = [
        analyze_audio_file(
            path,
            segment_seconds=segment_seconds,
            overlap_seconds=overlap_seconds,
            max_analysis_seconds=max_analysis_seconds,
            model_path=model_path,
            threshold=threshold,
        )
        for path in audio_paths
    ]
    summary = build_audio_report_summary(rows, threshold=threshold, max_analysis_seconds=max_analysis_seconds)
    return {
        "version": AUDIO_REPORT_VERSION,
        "created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "target": str(target_path),
        "artifact_root": str(artifact_path),
        "evidence_scope": AUDIO_TRIAGE_SCOPE,
        "claim_ceiling": str(summary.get("claim_ceiling") or "unsupported"),
        "sample_counts": summary.get("sample_counts", {}),
        "codec_notes": summary.get("codec_notes", {}),
        "metric_output": summary.get("metric_output", {}),
        "config": {
            "extract_video_audio_tracks": extract_video_audio_tracks,
            "segment_seconds": segment_seconds,
            "overlap_seconds": overlap_seconds,
            "max_analysis_seconds": max_analysis_seconds,
            "sample_rate": sample_rate,
            "model_path": str(model_path) if model_path else "",
            "threshold": threshold,
        },
        "summary": summary,
        "extract_results": extract_results,
        "items": rows,
        "limitations": [
            "Audio deepfake detection is sensitive to codec, microphone, speaker, room, language, and replay/re-recording shifts.",
            "A model score should be calibrated on held-out audio data before strong claims.",
        ],
    }


def analyze_audio_file(
    path: Path | str,
    *,
    segment_seconds: float = DEFAULT_AUDIO_SEGMENT_SECONDS,
    overlap_seconds: float = DEFAULT_AUDIO_OVERLAP_SECONDS,
    max_analysis_seconds: float = DEFAULT_MAX_ANALYSIS_SECONDS,
    model_path: Path | str | None = None,
    threshold: int = 67,
) -> dict[str, object]:
    audio_path = Path(path)
    metadata = build_audio_metadata(audio_path)
    signal = analyze_audio_signal(
        audio_path,
        segment_seconds=segment_seconds,
        overlap_seconds=overlap_seconds,
        max_analysis_seconds=max_analysis_seconds,
    )
    model = analyze_audio_model(audio_path, model_path)
    metadata_score, metadata_reasons = _metadata_score(metadata, audio_path)
    metadata_anomalies = _audio_metadata_anomalies(metadata)
    signal_score = signal.score if signal.available else 0
    model_score = model.score if model and model.available else 0
    score = max(metadata_score, signal_score, model_score)
    taxonomy = _audio_taxonomy(
        audio_path,
        metadata=metadata,
        signal=signal,
        model=model,
        metadata_reasons=metadata_reasons,
        metadata_anomalies=metadata_anomalies,
        score=score,
        threshold=threshold,
    )
    evidence = []
    if metadata_score:
        evidence.append({"type": "metadata", "score": metadata_score, "detail": "; ".join(metadata_reasons)})
    if signal.available:
        evidence.append(
            {
                "type": "signal",
                "score": signal_score,
                "detail": (
                    f"rms={signal.rms:.4f}, peak={signal.peak:.4f}, clipping={signal.clipping_ratio:.4f}, "
                    f"silence={signal.silence_ratio:.4f}, zcr={signal.zero_crossing_rate:.4f}"
                ),
            }
        )
    if model is not None:
        evidence.append(
            {
                "type": "model",
                "score": model_score,
                "detail": model.detail,
                "available": model.available,
                "model": model.model,
                "label": model.label,
                "failure_code": model.failure_code,
                "claim_ceiling": model.claim_ceiling,
            }
        )
    predicted = "unsupported" if taxonomy["class"] == "unsupported" else ("ai" if score >= threshold else "inconclusive_or_bonafide")
    claim_ceiling = "unsupported" if taxonomy["class"] == "unsupported" else "sample-only"
    return {
        "version": AUDIO_ANALYSIS_VERSION,
        "path": str(audio_path),
        "name": audio_path.name,
        "size_bytes": _safe_size(audio_path),
        "score": score,
        "threshold": threshold,
        "predicted": predicted,
        "confidence": _confidence_for_score(score),
        "claim_ceiling": claim_ceiling,
        "codec": _audio_codec_summary(metadata, signal),
        "metadata": metadata,
        "metadata_anomalies": metadata_anomalies,
        "signal": signal.to_json(),
        "model": model.to_json() if model else {},
        "profile_evidence": _profile_evidence(model),
        "evidence_class": taxonomy["class"],
        "taxonomy": taxonomy,
        "evidence": evidence,
        "top_segments": signal.top_segments if signal.available else [],
        "limitations": _dedupe(
            [
                *(signal.limitations if signal else []),
                *([model.detail] if model and not model.available else []),
                *string_list(taxonomy.get("limitations")),
                "Exact voice generator attribution is not claimed unless provenance or labeled source data supports it.",
            ]
        ),
    }


def write_audio_analysis_report(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _pcm_to_mono(raw: bytes, *, channels: int, sample_width: int) -> list[float]:
    if not raw or channels < 1:
        return []
    samples: list[float] = []
    frame_width = channels * sample_width
    usable = len(raw) - (len(raw) % frame_width)
    for offset in range(0, usable, frame_width):
        values = []
        for channel in range(channels):
            start = offset + channel * sample_width
            values.append(_decode_pcm_sample(raw[start : start + sample_width], sample_width))
        samples.append(sum(values) / max(1, len(values)))
    return samples


def _decode_pcm_sample(chunk: bytes, sample_width: int) -> float:
    if sample_width == 1:
        return (chunk[0] - 128) / 128.0
    if sample_width == 2:
        return struct.unpack("<h", chunk)[0] / 32768.0
    if sample_width == 3:
        value = int.from_bytes(chunk + (b"\xff" if chunk[-1] & 0x80 else b"\x00"), "little", signed=True)
        return value / 8_388_608.0
    if sample_width == 4:
        return struct.unpack("<i", chunk)[0] / 2_147_483_648.0
    return 0.0


def _feature_summary(samples: list[float]) -> dict[str, float]:
    if not samples:
        return {"rms": 0.0, "peak": 0.0, "clipping_ratio": 0.0, "silence_ratio": 0.0, "zero_crossing_rate": 0.0}
    count = len(samples)
    rms = math.sqrt(sum(sample * sample for sample in samples) / count)
    peak = max(abs(sample) for sample in samples)
    clipping = sum(1 for sample in samples if abs(sample) >= 0.98) / count
    silence = sum(1 for sample in samples if abs(sample) < 0.01) / count
    crossings = 0
    previous = samples[0]
    for sample in samples[1:]:
        if (previous < 0 <= sample) or (previous >= 0 > sample):
            crossings += 1
        previous = sample
    return {
        "rms": round(rms, 8),
        "peak": round(peak, 8),
        "clipping_ratio": round(clipping, 8),
        "silence_ratio": round(silence, 8),
        "zero_crossing_rate": round(crossings / max(1, count - 1), 8),
    }


def _segment_features(samples: list[float], *, sample_rate: int, segment_seconds: float, overlap_seconds: float) -> list[dict[str, object]]:
    if not samples or sample_rate <= 0:
        return []
    window = max(1, int(max(0.1, segment_seconds) * sample_rate))
    hop = max(1, int(max(0.1, segment_seconds - overlap_seconds) * sample_rate))
    rows: list[dict[str, object]] = []
    start = 0
    while start < len(samples):
        end = min(len(samples), start + window)
        chunk = samples[start:end]
        features = _feature_summary(chunk)
        score = _weak_signal_score(features)
        rows.append(
            {
                "start_seconds": round(start / sample_rate, 3),
                "end_seconds": round(end / sample_rate, 3),
                "score": score,
                **features,
            }
        )
        if end == len(samples):
            break
        start += hop
    return sorted(rows, key=lambda row: int_value(row.get("score")), reverse=True)


def _weak_signal_score(features: dict[str, float]) -> int:
    score = 0
    clipping = features.get("clipping_ratio", 0.0)
    silence = features.get("silence_ratio", 0.0)
    zcr = features.get("zero_crossing_rate", 0.0)
    rms = features.get("rms", 0.0)
    if clipping >= 0.03:
        score += 18
    elif clipping >= 0.01:
        score += 10
    if silence >= 0.72:
        score += 10
    elif silence <= 0.01 and rms >= 0.04:
        score += 6
    if zcr >= 0.28 or (0 < zcr <= 0.006):
        score += 8
    if rms <= 0.002 or rms >= 0.45:
        score += 6
    return min(40, score)


def _metadata_score(metadata: dict[str, object], audio_path: Path) -> tuple[int, list[str]]:
    marker_fields = {
        "tags": metadata.get("tags") if isinstance(metadata.get("tags"), dict) else {},
        "filename": audio_path.name,
    }
    blob = json.dumps(marker_fields, ensure_ascii=False).lower()
    markers = {
        "elevenlabs": "ElevenLabs marker",
        "play.ht": "PlayHT marker",
        "playht": "PlayHT marker",
        "resemble": "Resemble AI marker",
        "coqui": "Coqui/XTTS marker",
        "xtts": "XTTS marker",
        "bark": "Bark TTS marker",
        "tortoise": "Tortoise TTS marker",
        "openvoice": "OpenVoice marker",
        "styletts": "StyleTTS marker",
        "suno": "Suno marker",
        "udio": "Udio marker",
        "tts": "generic TTS marker",
        "voice clone": "voice cloning marker",
        "synthetic": "synthetic audio marker",
    }
    hits = [reason for marker, reason in markers.items() if _contains_metadata_marker(blob, marker)]
    if any("ElevenLabs" in hit or "Resemble" in hit or "OpenVoice" in hit for hit in hits):
        return 72, hits[:5]
    if hits:
        return min(65, 30 + len(hits) * 12), hits[:5]
    return 0, []


def _audio_metadata_anomalies(metadata: dict[str, object]) -> list[str]:
    anomalies: list[str] = []
    if not metadata.get("available"):
        anomalies.append("metadata_unavailable_or_unreadable")
    streams = metadata.get("streams", [])
    if metadata.get("available") and not streams:
        anomalies.append("no_audio_stream_reported")
    tags = object_value(metadata.get("tags"))
    tag_blob = " ".join(str(value).lower() for value in tags.values())
    format_payload = object_value(metadata.get("format"))
    format_name = str(format_payload.get("format_name") or "").lower()
    if any(marker in f"{tag_blob} {format_name}" for marker in ("lavf", "lavc", "ffmpeg", "adobe", "premiere", "audition", "capcut", "handbrake")):
        anomalies.append("edit_or_transcode_tool_trace")
    return anomalies


def _audio_codec_summary(metadata: dict[str, object], signal: AudioSignalFeatures) -> dict[str, object]:
    return {
        "metadata_available": bool(metadata.get("available")),
        "signal_available": signal.available,
        "codec_name": str(metadata.get("codec_name") or ("pcm_wav" if signal.available else "")),
        "sample_rate": int_value(metadata.get("sample_rate"), default=signal.sample_rate),
        "duration_seconds": float_value(metadata.get("duration_seconds"), default=signal.duration_seconds),
        "channels": int_value(metadata.get("channels"), default=signal.channels),
        "bit_rate": int_value(metadata.get("bit_rate")),
        "parse_error": signal.error or str(metadata.get("error") or ""),
    }


def _profile_evidence(model: AudioModelAnalysis | None) -> dict[str, object]:
    if model is None:
        return {
            "available": False,
            "model": "",
            "source": "",
            "score": None,
            "label": "",
            "failure_code": "",
            "claim_ceiling": "sample-only",
            "limitations": ["No audio model profile was supplied."],
        }
    payload = model.to_json()
    return {
        "available": bool(payload.get("available")),
        "model": str(payload.get("model") or ""),
        "source": str(payload.get("source") or ""),
        "score": payload.get("score"),
        "label": str(payload.get("label") or ""),
        "detail": str(payload.get("detail") or ""),
        "failure_code": str(payload.get("failure_code") or ""),
        "claim_ceiling": str(payload.get("claim_ceiling") or "sample-only"),
        "limitations": payload.get("limitations", []) if isinstance(payload.get("limitations"), list) else [],
    }


def _audio_taxonomy(
    audio_path: Path,
    *,
    metadata: dict[str, object],
    signal: AudioSignalFeatures,
    model: AudioModelAnalysis | None,
    metadata_reasons: list[str],
    metadata_anomalies: list[str],
    score: int,
    threshold: int,
) -> dict[str, object]:
    model_payload = model.to_json() if model is not None else {}
    text = " ".join(
        [
            audio_path.name,
            " ".join(metadata_reasons),
            str(model_payload.get("label") or ""),
            str(model_payload.get("detail") or ""),
        ]
    ).lower()
    limitations: list[str] = []
    if not signal.available and not metadata.get("available"):
        limitations.append("Audio could not be parsed as readable metadata or PCM WAV signal features.")
        parse_error = signal.error or str(metadata.get("error") or "unknown audio parse failure")
        return {
            "class": "unsupported",
            "supported_classes": AUDIO_TAXONOMY_CLASSES,
            "reason": f"audio parse unavailable: {parse_error}",
            "score_threshold": threshold,
            "limitations": limitations,
        }
    if _has_audio_taxonomy_marker(text, ("voice conversion", "voice-conversion", "converted voice", "voice clone", "openvoice")):
        audio_class = "voice_conversion"
        reason = "voice conversion or cloning evidence appeared in profile, sidecar, or metadata."
    elif _has_audio_taxonomy_marker(text, ("generated", "synthetic", "deepfake", "fake", "tts", "elevenlabs", "suno", "udio", "ai speech")):
        audio_class = "generated_speech"
        reason = "generated speech evidence appeared in profile, sidecar, or metadata."
    elif _has_audio_taxonomy_marker(text, ("replay", "spoofing", "spoof")):
        audio_class = "replay_spoof"
        reason = "spoof/replay evidence appeared in profile, sidecar, or metadata."
    elif "edit_or_transcode_tool_trace" in metadata_anomalies:
        audio_class = "edited_transcoded"
        reason = "metadata indicates editing or transcoding traces."
    else:
        audio_class = "bonafide_or_inconclusive"
        reason = "no specific spoof class was supported by current evidence."
    if score < threshold and audio_class in {"generated_speech", "voice_conversion", "replay_spoof"}:
        limitations.append("Taxonomy hint is below the active decision threshold; treat it as triage context.")
    return {
        "class": audio_class,
        "supported_classes": AUDIO_TAXONOMY_CLASSES,
        "reason": reason,
        "score_threshold": threshold,
        "limitations": limitations,
    }


def _has_audio_taxonomy_marker(text: str, markers: tuple[str, ...]) -> bool:
    return any(_contains_metadata_marker(text, marker) for marker in markers)


def _contains_metadata_marker(blob: str, marker: str) -> bool:
    pattern = rf"(?<![a-z0-9]){re.escape(marker.lower())}(?![a-z0-9])"
    return re.search(pattern, blob) is not None


def _metadata_tags(fmt: dict[str, object], streams: list[dict[str, object]]) -> dict[str, str]:
    tags: dict[str, str] = {}
    for key, value in object_items(fmt.get("tags")):
        tags[f"format.{key}"] = str(value)
    for index, stream in enumerate(streams):
        for key, value in object_items(stream.get("tags")):
            tags[f"stream.{index}.{key}"] = str(value)
    return tags


def _first_stream_int(streams: list[dict[str, object]], key: str) -> int:
    for stream in streams:
        value = _optional_int(stream.get(key))
        if value:
            return value
    return 0


def _first_stream_float(streams: list[dict[str, object]], key: str) -> float:
    for stream in streams:
        value = _optional_float(stream.get(key))
        if value:
            return value
    return 0.0


def _optional_int(value: object) -> int:
    return int_value(value)


def _optional_float(value: object) -> float:
    return float_value(value)


def _safe_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _safe_stem(path: Path) -> str:
    return "__".join(part.replace("/", "_").replace("\\", "_") for part in path.with_suffix("").parts)


def _confidence_for_score(score: int) -> str:
    if score >= 82:
        return "high"
    if score >= 65:
        return "medium"
    if score >= 45:
        return "low"
    if score > 0:
        return "very_low"
    return "unknown"


def _dedupe(items: list[str]) -> list[str]:
    seen = set()
    output = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        output.append(item)
    return output
