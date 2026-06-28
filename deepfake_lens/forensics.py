from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path


FORENSIC_SCHEMA_VERSION = "forensic-evidence-v1"
VIDEO_METADATA_VERSION = "video-metadata-ffprobe-v1"


SOFTWARE_RULES = [
    ("adobe", "Adobe tool trace", ("adobe", "photoshop", "premiere", "after effects", "media encoder", "firefly")),
    ("davinci-resolve", "DaVinci Resolve trace", ("davinci", "blackmagic")),
    ("capcut", "CapCut trace", ("capcut", "jianying")),
    ("canva", "Canva trace", ("canva",)),
    ("runway", "Runway trace", ("runway", "gen-")),
    ("topaz", "Topaz trace", ("topaz",)),
    ("ffmpeg", "FFmpeg/libav trace", ("ffmpeg", "lavf", "lavc", "libav")),
    ("handbrake", "HandBrake trace", ("handbrake",)),
    ("apple-videotoolbox", "Apple VideoToolbox trace", ("videotoolbox", "quicktime", "com.apple")),
    ("obs", "OBS trace", ("obs studio", "obs")),
    ("stable-diffusion", "Stable Diffusion metadata trace", ("stable diffusion", "automatic1111", "comfyui", "ksampler")),
    ("openai", "OpenAI/Sora trace", ("openai", "sora", "dall-e", "gpt image")),
    ("google", "Google Imagen/Veo trace", ("imagen", "veo", "gemini", "synthid")),
]


def build_file_integrity(path: Path | str) -> dict[str, object]:
    file_path = Path(path)
    stat = file_path.stat()
    sha256 = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    blake2b = hashlib.blake2b(digest_size=32)
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            sha256.update(chunk)
            md5.update(chunk)
            blake2b.update(chunk)
    return {
        "version": FORENSIC_SCHEMA_VERSION,
        "path": str(file_path),
        "size_bytes": stat.st_size,
        "sha256": sha256.hexdigest(),
        "md5": md5.hexdigest(),
        "blake2b_256": blake2b.hexdigest(),
        "mtime_utc": _timestamp(stat.st_mtime),
        "ctime_utc": _timestamp(stat.st_ctime),
        "analyzed_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "chain_of_custody": {
            "status": "single-local-observation",
            "note": "Hash and filesystem timestamps were recorded locally; no external custody ledger was verified.",
        },
    }


def build_video_metadata(path: Path | str) -> dict[str, object]:
    file_path = Path(path)
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        return {
            "version": VIDEO_METADATA_VERSION,
            "available": False,
            "path": str(file_path),
            "tool": "ffprobe",
            "error": "ffprobe is not installed",
            "format": {},
            "streams": [],
        }
    command = [
        ffprobe,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    completed = subprocess.run(command, check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if completed.returncode != 0:
        return {
            "version": VIDEO_METADATA_VERSION,
            "available": False,
            "path": str(file_path),
            "tool": "ffprobe",
            "returncode": completed.returncode,
            "error": completed.stderr[-2000:] or "ffprobe failed",
            "format": {},
            "streams": [],
        }
    try:
        payload = json.loads(completed.stdout or "{}")
    except json.JSONDecodeError as exc:
        return {
            "version": VIDEO_METADATA_VERSION,
            "available": False,
            "path": str(file_path),
            "tool": "ffprobe",
            "error": str(exc),
            "format": {},
            "streams": [],
        }
    format_payload = payload.get("format", {}) if isinstance(payload.get("format"), dict) else {}
    streams_payload = payload.get("streams", []) if isinstance(payload.get("streams"), list) else []
    return {
        "version": VIDEO_METADATA_VERSION,
        "available": True,
        "path": str(file_path),
        "tool": "ffprobe",
        "format": _compact_format(format_payload),
        "streams": [_compact_stream(stream) for stream in streams_payload if isinstance(stream, dict)],
    }


def flatten_video_metadata(video_metadata: dict[str, object] | None) -> dict[str, str]:
    if not video_metadata:
        return {}
    flattened: dict[str, str] = {}
    fmt = _dict_value(video_metadata.get("format"))
    for key, value in fmt.items():
        if key == "filename":
            continue
        if isinstance(value, (str, int, float, bool)):
            flattened[f"video.format.{key}"] = str(value)
        elif key == "tags" and isinstance(value, dict):
            for tag_key, tag_value in value.items():
                flattened[f"video.format.tags.{tag_key}"] = str(tag_value)
    streams = _dict_rows(video_metadata.get("streams"))
    for index, stream in enumerate(streams[:8]):
        for key, value in stream.items():
            if isinstance(value, (str, int, float, bool)):
                flattened[f"video.stream.{index}.{key}"] = str(value)
            elif key == "tags" and isinstance(value, dict):
                for tag_key, tag_value in value.items():
                    flattened[f"video.stream.{index}.tags.{tag_key}"] = str(tag_value)
    return flattened


def build_software_traces(metadata: dict[str, str] | None = None, video_metadata: dict[str, object] | None = None) -> dict[str, object]:
    evidence = dict(metadata or {})
    evidence.update(flatten_video_metadata(video_metadata))
    blob = "\n".join(
        f"{key}: {value}"
        for key, value in evidence.items()
        if not _path_like_metadata_key(key)
    ).lower()
    traces = []
    for key, label, markers in SOFTWARE_RULES:
        hits = [marker for marker in markers if marker in blob]
        if not hits:
            continue
        traces.append(
            {
                "key": key,
                "label": label,
                "markers": hits[:6],
                "confidence": "high" if len(hits) >= 2 else "medium",
            }
        )
    return {
        "version": FORENSIC_SCHEMA_VERSION,
        "available": bool(evidence),
        "traces": traces,
        "trace_count": len(traces),
        "interpretation": "editing_or_generation_tool_trace" if traces else "no_known_tool_trace",
        "limitations": [
            "Software traces can indicate editing/export history, but they do not prove the visual content is AI-generated.",
            "Missing metadata is common after social-media upload, transcoding, screenshots, or privacy-stripping workflows.",
        ],
    }


def build_timeline_consistency(
    path: Path | str,
    *,
    metadata: dict[str, str] | None = None,
    video_metadata: dict[str, object] | None = None,
    content_provenance: dict[str, object] | None = None,
) -> dict[str, object]:
    file_path = Path(path)
    observations = _filesystem_observations(file_path)
    observations.extend(_time_observations(metadata or {}, prefix="metadata"))
    observations.extend(_time_observations(flatten_video_metadata(video_metadata), prefix="video"))
    provenance_status = str((content_provenance or {}).get("status", "missing"))
    issues = []
    now = datetime.now(timezone.utc)
    parsed_times = [item for item in observations if isinstance(item.get("timestamp"), str)]
    for item in parsed_times:
        parsed = _parse_time(str(item["timestamp"]))
        if not parsed:
            continue
        if parsed > now.replace(microsecond=0):
            issues.append({"type": "future_timestamp", "source": item["source"], "detail": item["timestamp"]})
        if parsed.year <= 1971:
            issues.append({"type": "epoch_like_timestamp", "source": item["source"], "detail": item["timestamp"]})
    filesystem_times = [
        _parse_time(str(item.get("timestamp", "")))
        for item in observations
        if str(item.get("source", "")).startswith("filesystem")
    ]
    metadata_times = [
        _parse_time(str(item.get("timestamp", "")))
        for item in observations
        if not str(item.get("source", "")).startswith("filesystem")
    ]
    filesystem_times = [item for item in filesystem_times if item is not None]
    metadata_times = [item for item in metadata_times if item is not None]
    if filesystem_times and metadata_times:
        max_gap_seconds = max(abs((fs_time - meta_time).total_seconds()) for fs_time in filesystem_times for meta_time in metadata_times)
        if max_gap_seconds > 365 * 24 * 3600:
            issues.append({"type": "large_filesystem_metadata_time_gap", "detail": f"{int(max_gap_seconds // 86400)} days"})
    if provenance_status in {"tampered", "stripped"}:
        issues.append({"type": "provenance_integrity_warning", "detail": provenance_status})
    return {
        "version": FORENSIC_SCHEMA_VERSION,
        "available": bool(observations),
        "status": "suspicious" if issues else "consistent_or_insufficient",
        "issue_count": len(issues),
        "issues": issues[:20],
        "observations": observations[:40],
        "limitations": [
            "Timeline checks compare available local timestamps only; clock drift, platform re-encoding, and exports can be benign causes.",
            "A consistent timeline does not prove authenticity.",
        ],
    }


def build_evidence_panel(
    *,
    score: int,
    band: str,
    signals: list[dict[str, object]],
    content_provenance: dict[str, object] | None = None,
    file_integrity: dict[str, object] | None = None,
    timeline_consistency: dict[str, object] | None = None,
    software_traces: dict[str, object] | None = None,
    video_metadata: dict[str, object] | None = None,
) -> dict[str, object]:
    provenance_status = str((content_provenance or {}).get("status", "missing"))
    rows = [
        _panel_row("detector_consensus", "Detector consensus", score >= 67, score >= 35, f"score={score}, band={band}"),
        _panel_row("content_provenance", "C2PA/Content Credentials", provenance_status in {"verified", "tampered", "stripped"}, provenance_status != "missing", provenance_status),
        _panel_row("timeline", "Timeline consistency", str((timeline_consistency or {}).get("status", "")) == "suspicious", bool((timeline_consistency or {}).get("available")), f"issues={(timeline_consistency or {}).get('issue_count', 0)}"),
        _panel_row("software_trace", "Software/export trace", False, bool((software_traces or {}).get("trace_count")), f"traces={(software_traces or {}).get('trace_count', 0)}"),
        _panel_row("file_integrity", "Hash/integrity", False, bool(file_integrity), str((file_integrity or {}).get("sha256", ""))[:12]),
    ]
    if video_metadata is not None:
        rows.append(_panel_row("video_metadata", "Video container metadata", False, bool(video_metadata.get("available")), "ffprobe" if video_metadata.get("available") else str(video_metadata.get("error", ""))[:80]))
    strong_rows = [row for row in rows if row["status"] == "strong"]
    moderate_rows = [row for row in rows if row["status"] == "moderate"]
    top_signal = str(signals[0].get("title", "")) if signals else "none"
    has_review_signal = score >= 35 or provenance_status != "missing" or str((timeline_consistency or {}).get("status", "")) == "suspicious" or _int_value((software_traces or {}).get("trace_count")) > 0
    return {
        "version": FORENSIC_SCHEMA_VERSION,
        "overall": "strong_evidence" if strong_rows else "review_needed" if has_review_signal else "limited_evidence",
        "top_signal": top_signal,
        "rows": rows,
        "summary": {
            "strong": len(strong_rows),
            "moderate": len(moderate_rows),
            "weak": sum(1 for row in rows if row["status"] == "weak"),
        },
    }


def forensic_signal_weights(timeline_consistency: dict[str, object] | None, software_traces: dict[str, object] | None) -> list[tuple[str, str, int]]:
    weighted = []
    if timeline_consistency and timeline_consistency.get("status") == "suspicious":
        weighted.append(("타임라인 불일치", f"metadata/filesystem timeline issues={timeline_consistency.get('issue_count', 0)}", 14))
    if software_traces and _int_value(software_traces.get("trace_count")) > 0:
        labels = [str(row.get("label", "")) for row in _dict_rows(software_traces.get("traces"))]
        weighted.append(("편집/생성 소프트웨어 흔적", ", ".join(labels[:3]) or "Known tool trace detected.", 10))
    return weighted


def _compact_format(payload: dict[str, object]) -> dict[str, object]:
    allowed = ("filename", "format_name", "format_long_name", "duration", "size", "bit_rate", "probe_score", "tags")
    return {key: payload[key] for key in allowed if key in payload}


def _compact_stream(payload: dict[str, object]) -> dict[str, object]:
    allowed = (
        "index",
        "codec_type",
        "codec_name",
        "codec_long_name",
        "profile",
        "width",
        "height",
        "pix_fmt",
        "avg_frame_rate",
        "r_frame_rate",
        "start_time",
        "start_pts",
        "time_base",
        "duration",
        "duration_ts",
        "bit_rate",
        "nb_frames",
        "disposition",
        "side_data_list",
        "tags",
    )
    return {key: payload[key] for key in allowed if key in payload}


def _timestamp(value: float) -> str:
    return datetime.fromtimestamp(value, timezone.utc).replace(microsecond=0).isoformat()


def _filesystem_observations(path: Path) -> list[dict[str, str]]:
    try:
        stat = path.stat()
    except OSError:
        return []
    return [
        {"source": "filesystem.mtime", "timestamp": _timestamp(stat.st_mtime)},
        {"source": "filesystem.ctime", "timestamp": _timestamp(stat.st_ctime)},
    ]


def _time_observations(metadata: dict[str, str], *, prefix: str) -> list[dict[str, str]]:
    keys = ("date", "time", "created", "creation", "modified", "modify", "encoded", "com.apple.quicktime.creationdate")
    observations = []
    for key, value in metadata.items():
        lowered = key.lower()
        if any(marker in lowered for marker in keys) or any(marker in str(value).lower() for marker in ("utc", "gmt", "+00:00")):
            observations.append({"source": f"{prefix}.{key}", "timestamp": str(value)[:120]})
    return observations


def _parse_time(value: str) -> datetime | None:
    cleaned = value.strip().replace("Z", "+00:00")
    candidates = [cleaned, cleaned.replace(" ", "T", 1)]
    for candidate in candidates:
        try:
            parsed = datetime.fromisoformat(candidate)
        except ValueError:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).replace(microsecond=0)
    return None


def _panel_row(key: str, label: str, strong: bool, available: bool, detail: str) -> dict[str, object]:
    return {
        "key": key,
        "label": label,
        "status": "strong" if strong else "moderate" if available else "weak",
        "detail": detail,
    }


def _path_like_metadata_key(key: str) -> bool:
    lowered = key.lower()
    return lowered in {"file.name", "file.stem", "file.path", "file.relative_path", "video.format.filename"} or lowered.endswith(".filename")


def _dict_value(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _dict_rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [_dict_value(item) for item in value if isinstance(item, dict)]


def _int_value(value: object) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(round(value))
    if not isinstance(value, str):
        return 0
    try:
        return int(round(float(value)))
    except ValueError:
        return 0
