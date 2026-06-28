from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .datasets import IMAGE_DATASET_EXTENSIONS
from .forensics import build_software_traces, build_timeline_consistency
from .json_types import object_rows, object_value

VIDEO_TIMELINE_FORENSICS_VERSION = "video-timeline-forensics-v1"


def build_video_timeline_forensics_report(plan: dict[str, object], video_report: dict[str, object] | None = None) -> dict[str, object]:
    input_mode = str(plan.get("input_mode") or "video_file")
    report_rows = _report_rows_by_path(video_report or {})
    videos = [_timeline_row(item, input_mode=input_mode, report_row=report_rows.get(str(item.get("path") or ""), {})) for item in object_rows(plan.get("items"))]
    return {
        "version": VIDEO_TIMELINE_FORENSICS_VERSION,
        "claim_ceiling": "sample-only",
        "input_mode": input_mode,
        "video_count": len(videos),
        "metadata_available_count": sum(1 for row in videos if bool(object_value(row.get("container_metadata")).get("available"))),
        "timeline_warning_count": sum(_int(object_value(row.get("timeline_consistency")).get("issue_count")) for row in videos),
        "videos": videos,
        "limitations": [
            "Container metadata, timestamps, and hashes are forensic context; they do not prove AI generation by themselves.",
            "Bounded frame sampling leaves unsampled ranges that must stay outside strong whole-video claims.",
        ],
    }


def write_video_timeline_forensics_report(
    path: Path | str,
    plan: dict[str, object],
    video_report: dict[str, object] | None = None,
) -> dict[str, object]:
    payload = build_video_timeline_forensics_report(plan, video_report=video_report)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _timeline_row(item: dict[str, object], *, input_mode: str, report_row: dict[str, object]) -> dict[str, object]:
    path = Path(str(item.get("path") or ""))
    frame_dir = Path(str(item.get("frame_dir") or ""))
    metadata = object_value(item.get("video_metadata"))
    frame_hashes = _frame_hashes(frame_dir)
    timeline = build_timeline_consistency(path, video_metadata=metadata) if path.exists() else _missing_timeline(path)
    return {
        "path": str(path),
        "label": str(item.get("label") or "unknown"),
        "input_mode": input_mode,
        "fixture_style": _fixture_style(path),
        "clip_sha256": _media_sha256(path),
        "frame_group_sha256": _directory_sha256(frame_dir),
        "frame_hash_count": len(frame_hashes),
        "frame_hashes": frame_hashes[:32],
        "container_metadata": metadata,
        "media_timing": _media_timing(metadata),
        "timeline_consistency": timeline,
        "software_traces": build_software_traces(video_metadata=metadata),
        "sampled_coverage": object_value(report_row.get("sampling_coverage")),
        "top_suspicious_frames": object_rows(report_row.get("top_frames")),
        "unsampled_range_limitations": _unsampled_limitations(item, report_row),
        "metadata_anomalies": _string_list(item.get("metadata_anomalies")),
        "analysis_state": "container_metadata_available" if metadata.get("available") else "container_metadata_unavailable",
    }


def _media_timing(metadata: dict[str, object]) -> dict[str, object]:
    streams = object_rows(metadata.get("streams"))
    video_streams = [stream for stream in streams if str(stream.get("codec_type") or "") == "video"]
    audio_streams = [stream for stream in streams if str(stream.get("codec_type") or "") == "audio"]
    video_durations = [_float(stream.get("duration")) for stream in video_streams]
    audio_durations = [_float(stream.get("duration")) for stream in audio_streams]
    mismatch = _duration_mismatch(video_durations, audio_durations)
    return {
        "duration_seconds": _float(object_value(metadata.get("format")).get("duration")),
        "bit_rate": object_value(metadata.get("format")).get("bit_rate"),
        "video_stream_count": len(video_streams),
        "audio_stream_count": len(audio_streams),
        "video_codecs": _stream_values(video_streams, "codec_name"),
        "audio_codecs": _stream_values(audio_streams, "codec_name"),
        "frame_rates": _stream_values(video_streams, "avg_frame_rate"),
        "time_bases": _stream_values(streams, "time_base"),
        "start_times": _stream_values(streams, "start_time"),
        "rotations": _rotation_values(video_streams),
        "edit_list_hint": _edit_list_hint(metadata),
        "audio_video_duration_mismatch_seconds": mismatch,
    }


def _duration_mismatch(video_durations: list[float | None], audio_durations: list[float | None]) -> float | None:
    known_video = [duration for duration in video_durations if duration is not None]
    known_audio = [duration for duration in audio_durations if duration is not None]
    if not known_video or not known_audio:
        return None
    return round(max(abs(video - audio) for video in known_video for audio in known_audio), 4)


def _report_rows_by_path(video_report: dict[str, object]) -> dict[str, dict[str, object]]:
    return {str(row.get("path") or ""): row for row in object_rows(video_report.get("videos"))}


def _frame_hashes(frame_dir: Path) -> list[str]:
    if not frame_dir.exists() or not frame_dir.is_dir():
        return []
    return [_file_sha256(path) for path in sorted(frame_dir.iterdir()) if path.suffix.lower() in IMAGE_DATASET_EXTENSIONS and path.is_file()]


def _media_sha256(path: Path) -> str:
    if path.is_file():
        return _file_sha256(path)
    if path.is_dir():
        return _directory_sha256(path)
    return ""


def _directory_sha256(path: Path) -> str:
    if not path.exists() or not path.is_dir():
        return ""
    digest = hashlib.sha256()
    for child in sorted(path.rglob("*")):
        if not child.is_file():
            continue
        digest.update(str(child.relative_to(path)).encode("utf-8"))
        digest.update(_file_sha256(child).encode("ascii"))
    return digest.hexdigest()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return ""
    return digest.hexdigest()


def _missing_timeline(path: Path) -> dict[str, object]:
    return {
        "version": "forensic-evidence-v1",
        "available": False,
        "status": "missing_source_container",
        "issue_count": 1,
        "issues": [{"type": "missing_source_container", "detail": str(path)}],
        "observations": [],
    }


def _unsampled_limitations(item: dict[str, object], report_row: dict[str, object]) -> list[str]:
    limitations = _string_list(item.get("limitations")) + _string_list(report_row.get("limitations"))
    limitations.append("bounded_sampling_cannot_prove_unsampled_ranges")
    return list(dict.fromkeys(limitations))


def _stream_values(streams: list[dict[str, object]], key: str) -> list[str]:
    return [str(stream.get(key)) for stream in streams if stream.get(key) not in {None, ""}]


def _rotation_values(streams: list[dict[str, object]]) -> list[str]:
    values: list[str] = []
    for stream in streams:
        tags = object_value(stream.get("tags"))
        if tags.get("rotate") not in {None, ""}:
            values.append(str(tags["rotate"]))
    return values


def _edit_list_hint(metadata: dict[str, object]) -> str:
    blob = json.dumps(metadata, ensure_ascii=False).lower()
    if "elst" in blob or "edit list" in blob:
        return "edit_list_hint_present"
    return "not_observed"


def _fixture_style(path: Path) -> str:
    return "truepic-20230212-zoetrope" if path.name.startswith("truepic-20230212-zoetrope") else ""


def _float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _int(value: object) -> int:
    number = _float(value)
    return 0 if number is None else int(round(number))


def _string_list(value: object) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []
