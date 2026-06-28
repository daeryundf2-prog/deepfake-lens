from __future__ import annotations

import json
import hashlib
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable

from .calibration import DEFAULT_THRESHOLD, quality_metrics, score_distribution
from .datasets import (
    DATASET_MANIFEST_VERSION,
    GROUND_TRUTH_SCHEMA_VERSION,
    IMAGE_DATASET_EXTENSIONS,
    is_negative_label,
    is_positive_label,
)
from .datasets import _generator_for, _label_for, _relative_path, _source_for, _split_for
from .face_video import build_face_manipulation_lane, build_face_video_benchmark
from .forensics import build_video_metadata
from .pixel import _basic_stats, _edge_values, _load_raster, _luminance_values
from .source_registry import match_ai_source_profile
from .video_benchmark import build_heldout_video_benchmark
from .video_clip_metrics import build_clip_aggregation


SUPPORTED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}
VIDEO_DETECTION_REPORT_VERSION = "video-detection-report-v1"
VIDEO_TEMPORAL_MODEL_NAME = "local-video-temporal-residual-v1"
DEFAULT_MAX_FRAMES_PER_VIDEO = 240
VIDEO_FILE_INPUT_MODE = "video_file"
EXISTING_FRAME_INPUT_MODE = "existing_frame_directory"
VIDEO_SAMPLE_ONLY_CEILING = "sample-only"


@dataclass(frozen=True)
class VideoPlanItem:
    path: str
    size_bytes: int
    frame_dir: str
    ffmpeg_command: list[str]
    label: str = "unknown"
    split: str = "unspecified"
    source: str = "unspecified"
    generator: str = ""
    source_label: str = ""
    source_family: str = ""
    source_confidence: str = "unknown"
    sampling_policy: dict[str, object] = field(default_factory=dict)
    video_metadata: dict[str, object] = field(default_factory=dict)
    metadata_anomalies: list[str] = field(default_factory=list)
    face_regions: list[dict[str, object]] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)

    def to_json(self) -> dict[str, object]:
        return asdict(self)


def discover_videos(root: Path | str, *, recursive: bool = True) -> list[Path]:
    root_path = Path(root)
    if root_path.is_file():
        return [root_path] if root_path.suffix.lower() in SUPPORTED_VIDEO_EXTENSIONS else []
    iterator: Iterable[Path] = root_path.rglob("*") if recursive else root_path.iterdir()
    return [path for path in iterator if path.is_file() and path.suffix.lower() in SUPPORTED_VIDEO_EXTENSIONS]


def video_frame_analysis_root(plan: dict[str, object], *, frame_root: Path | str, source_root: Path | str) -> Path:
    if str(plan.get("input_mode") or "") == EXISTING_FRAME_INPUT_MODE:
        return Path(source_root)
    return Path(frame_root)


def build_video_frame_plan(
    root: Path | str,
    *,
    output_root: Path | str,
    recursive: bool = True,
    sample_every_seconds: float = 2.0,
    max_frames_per_video: int = DEFAULT_MAX_FRAMES_PER_VIDEO,
) -> dict[str, object]:
    root_path = Path(root)
    output_path = Path(output_root)
    items: list[VideoPlanItem] = []
    max_frames = max(1, int(max_frames_per_video))
    sampling_policy = _sampling_policy(sample_every_seconds, max_frames_per_video=max_frames)
    for video_path in discover_videos(root_path, recursive=recursive):
        frame_dir = output_path / _safe_frame_dir(root_path, video_path)
        metadata = _video_metadata_for(root_path, video_path)
        video_metadata = build_video_metadata(video_path)
        metadata_anomalies = _metadata_anomalies(video_metadata)
        limitations = _plan_limitations(video_metadata, metadata_anomalies)
        command = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(video_path),
            "-vf",
            f"fps=1/{max(0.1, sample_every_seconds)}",
            "-frames:v",
            str(max_frames),
            str(frame_dir / "frame-%06d.png"),
        ]
        try:
            size = video_path.stat().st_size
        except OSError:
            size = 0
        items.append(
            VideoPlanItem(
                str(video_path),
                size,
                str(frame_dir),
                command,
                sampling_policy=sampling_policy,
                video_metadata=video_metadata,
                metadata_anomalies=metadata_anomalies,
                face_regions=_face_regions_for(video_path),
                limitations=limitations,
                **metadata,
            )
        )
    input_mode = VIDEO_FILE_INPUT_MODE
    if not items:
        items = _existing_frame_plan_items(
            root_path,
            sample_every_seconds=sample_every_seconds,
            max_frames_per_video=max_frames,
            recursive=recursive,
        )
        if items:
            input_mode = EXISTING_FRAME_INPUT_MODE
    plan_sampling_policy = (
        _existing_frame_sampling_policy(
            sample_every_seconds=sample_every_seconds,
            max_frames_per_video=max_frames,
        )
        if input_mode == EXISTING_FRAME_INPUT_MODE
        else sampling_policy
    )
    return {
        "version": "video-frame-plan-v1",
        "root": str(root_path),
        "output_root": str(output_path),
        "input_mode": input_mode,
        "claim_ceiling": _plan_claim_ceiling(input_mode=input_mode, items=items),
        "limitations": _plan_level_limitations(input_mode=input_mode, items=items),
        "sample_every_seconds": sample_every_seconds,
        "max_frames_per_video": max_frames,
        "sampling_policy": plan_sampling_policy,
        "ffmpeg_available": shutil.which("ffmpeg") is not None,
        "count": len(items),
        "items": [item.to_json() for item in items],
        "next_scan": f"python -m deepfake_lens scan {output_path} --recursive --pixel deep --heatmaps",
    }


def write_video_frame_plan(
    root: Path | str,
    output_path: Path | str,
    *,
    frame_root: Path | str,
    recursive: bool = True,
    sample_every_seconds: float = 2.0,
    max_frames_per_video: int = DEFAULT_MAX_FRAMES_PER_VIDEO,
) -> dict[str, object]:
    plan = build_video_frame_plan(
        root,
        output_root=frame_root,
        recursive=recursive,
        sample_every_seconds=sample_every_seconds,
        max_frames_per_video=max_frames_per_video,
    )
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return plan


def build_video_frame_manifest(plan: dict[str, object]) -> dict[str, object]:
    frame_root = _manifest_frame_root(plan)
    records = []
    for item in _plan_items(plan):
        frame_dir = Path(str(item.get("frame_dir") or ""))
        if not frame_dir.exists():
            continue
        frames = [
            path
            for path in sorted(frame_dir.iterdir(), key=lambda candidate: str(candidate))
            if path.is_file() and path.suffix.lower() in IMAGE_DATASET_EXTENSIONS
        ]
        for index, frame in enumerate(frames, start=1):
            records.append(
                {
                    "path": _relative_path(frame, frame_root),
                    "media_type": "video",
                    "label": str(item.get("label") or "unknown"),
                    "split": str(item.get("split") or "unspecified"),
                    "source": _video_frame_source(item),
                    "generator": str(item.get("generator") or ""),
                    "source_label": str(item.get("source_label") or ""),
                    "source_family": str(item.get("source_family") or ""),
                    "source_confidence": str(item.get("source_confidence") or "unknown"),
                    "video_path": str(item.get("path") or ""),
                    "video_frame_dir": str(item.get("frame_dir") or ""),
                    "video_frame_index": index,
                    "sample_timestamp_seconds": _frame_timestamp(index, _optional_float(plan.get("sample_every_seconds")) or 0.0),
                    "sha256": _file_sha256(frame),
                    "frame_sha256": _file_sha256(frame),
                    "clip_sha256": _clip_sha256(item),
                    "original_container": _original_container_manifest(item),
                    "frame_extraction": _frame_extraction_manifest(plan, item),
                    "sampling_coverage": _manifest_sampling_coverage(plan, item, sampled_frame_count=len(frames)),
                    "label_metadata": _label_metadata(item),
                    "source_dataset": str(item.get("source_dataset") or _default_video_source_dataset(plan)),
                    "license": str(item.get("license") or "internal-fixture-evaluation-only"),
                    "citation_url": str(item.get("citation_url") or "https://example.test/deepfake-lens-video-frame-fallback"),
                    "label_source": str(item.get("label_source") or "frame_manifest"),
                    "sampling_policy": item.get("sampling_policy", plan.get("sampling_policy", {})),
                    "size_bytes": _safe_size(frame),
                }
            )
    return {
        "version": DATASET_MANIFEST_VERSION,
        "schema_version": GROUND_TRUTH_SCHEMA_VERSION,
        "media": "video-frames",
        "video_plan_version": plan.get("version", ""),
        "summary": _manifest_summary(frame_root, records),
        "records": records,
        "notes": [
            "Frame labels are inherited from source video folder/sidecar labels.",
            "Run eval with this manifest to score extracted frames, then write a video detection report for video-level aggregation.",
        ],
    }


def write_video_frame_manifest(path: Path | str, plan: dict[str, object]) -> dict[str, object]:
    payload = build_video_frame_manifest(plan)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def build_video_detection_report(plan: dict[str, object], eval_payload: dict[str, object], *, threshold: int | None = None) -> dict[str, object]:
    active_threshold = _clamped_threshold(threshold if threshold is not None else eval_payload.get("threshold", DEFAULT_THRESHOLD))
    raw_eval_rows = eval_payload.get("items")
    eval_rows = [row for row in raw_eval_rows if isinstance(row, dict)] if isinstance(raw_eval_rows, list) else []
    grouped = _group_eval_rows_by_video(plan, eval_rows)
    videos = []
    score_pairs: list[tuple[int, bool]] = []
    frame_root = _manifest_frame_root(plan)
    for item in _plan_items(plan):
        rows = grouped.get(str(item.get("frame_dir") or ""), [])
        scores = [_safe_int(row.get("score")) for row in rows]
        frame_pixel_scores = [
            _safe_int(row.get("pixel_score"))
            for row in rows
            if isinstance(row.get("pixel_score"), (int, float))
        ]
        frame_score = max(scores) if scores else 0
        frame_pixel_score = max(frame_pixel_scores) if frame_pixel_scores else 0
        high_raw_pixel_score = frame_pixel_score if frame_pixel_score >= 72 else 0
        temporal_motion = _temporal_motion_signal(Path(str(item.get("frame_dir") or "")))
        temporal_score = _safe_int(temporal_motion.get("score")) if temporal_motion.get("available") else 0
        clip_aggregation = build_clip_aggregation(rows, threshold=active_threshold, temporal_motion_score=temporal_score)
        video_score = _safe_int(clip_aggregation.get("clip_level_score"))
        label = str(item.get("label") or "unknown")
        unsupported = len(rows) == 0
        predicted = "unsupported" if unsupported else ("ai" if video_score >= active_threshold else "real")
        positive = is_positive_label(label)
        if not unsupported and (is_positive_label(label) or is_negative_label(label)):
            score_pairs.append((video_score, positive))
        sample_every_seconds = _optional_float(plan.get("sample_every_seconds")) or 0.0
        timeline = _timeline_summary(rows, active_threshold, sample_every_seconds)
        raw_metadata_anomalies = item.get("metadata_anomalies")
        metadata_anomalies = [str(value) for value in raw_metadata_anomalies] if isinstance(raw_metadata_anomalies, list) else []
        sampling_coverage = _sampling_coverage(plan, item, rows)
        limitations = _video_limitations(item, rows, temporal_motion, sampling_coverage=sampling_coverage)
        evidence_class = _video_evidence_class(item, predicted, metadata_anomalies)
        claim_ceiling = _video_item_claim_ceiling(plan, sampling_coverage=sampling_coverage)
        video_row = {
            "path": str(item.get("path") or ""),
            "label": label,
            "split": str(item.get("split") or "unspecified"),
            "source": str(item.get("source") or "unspecified"),
            "generator": str(item.get("generator") or ""),
            "source_label": str(item.get("source_label") or ""),
            "frame_dir": str(item.get("frame_dir") or ""),
            "frame_count": len(rows),
            "claim_ceiling": claim_ceiling,
            "sampling_policy": item.get("sampling_policy", plan.get("sampling_policy", {})),
            "sampling_coverage": sampling_coverage,
            "sampled_timestamps": _sampled_timestamps(rows, sample_every_seconds),
            "frame_hashes": _frame_hashes(rows, frame_root),
            "metadata": item.get("video_metadata", {}),
            "metadata_lane": _metadata_lane(item),
            "audio_lip_sync_lane": _audio_lip_sync_lane(item),
            "frame_pixel_lane": _frame_pixel_lane(frame_pixel_scores, high_raw_pixel_score),
            "metadata_anomalies": metadata_anomalies,
            "profile_scores": _profile_scores(rows),
            "limitations": limitations,
            "evidence_class": evidence_class,
            "score": video_score,
            "frame_score": frame_score,
            "frame_pixel_score": frame_pixel_score,
            "high_raw_pixel_score": high_raw_pixel_score,
            "frame_score_distribution": clip_aggregation.get("frame_score_distribution", {}),
            "top_k_frame_score": clip_aggregation.get("top_k_frame_score"),
            "mean_frame_score": clip_aggregation.get("mean_frame_score"),
            "temporal_inconsistency_score": clip_aggregation.get("temporal_inconsistency_score"),
            "clip_level_score": video_score,
            "temporal_motion_score": temporal_score,
            "score_aggregation": clip_aggregation.get("score_aggregation", ""),
            "score_summary": _score_summary(scores),
            "temporal_motion": temporal_motion,
            "timeline": timeline,
            "ai_frame_count": sum(1 for score in scores if score >= active_threshold),
            "predicted": predicted if is_positive_label(label) or is_negative_label(label) else "",
            "correct": (predicted == "ai") == positive if not unsupported and (is_positive_label(label) or is_negative_label(label)) else False,
            "top_frames": _top_frames(rows, sample_every_seconds=sample_every_seconds, frame_root=frame_root),
        }
        video_row["face_manipulation_lane"] = build_face_manipulation_lane(item, rows, threshold=active_threshold)
        videos.append(video_row)
    baseline_metrics: dict[str, object] = dict(quality_metrics(score_pairs, active_threshold)) if score_pairs else {"samples": 0}
    heldout_video_benchmark = build_heldout_video_benchmark(
        videos,
        baseline_metrics,
        threshold=active_threshold,
        plan_claim_ceiling=str(plan.get("claim_ceiling") or VIDEO_SAMPLE_ONLY_CEILING),
        input_mode=str(plan.get("input_mode") or VIDEO_FILE_INPUT_MODE),
    )
    claim_ceiling = str(heldout_video_benchmark.get("claim_ceiling") or _report_claim_ceiling(plan, videos))
    face_video_benchmark = build_face_video_benchmark(
        videos,
        baseline_metrics=baseline_metrics,
        threshold=active_threshold,
        report_claim_ceiling=claim_ceiling,
    )
    return {
        "version": VIDEO_DETECTION_REPORT_VERSION,
        "claim_ceiling": claim_ceiling,
        "threshold": active_threshold,
        "threshold_source": eval_payload.get("threshold_source", ""),
        "root": plan.get("root", ""),
        "frame_root": plan.get("output_root", ""),
        "input_mode": plan.get("input_mode", VIDEO_FILE_INPUT_MODE),
        "sample_every_seconds": plan.get("sample_every_seconds"),
        "sampling_policy": plan.get("sampling_policy", {}),
        "sampling_coverage": _report_sampling_coverage(videos),
        "frame_coverage": heldout_video_benchmark.get("frame_coverage", {}),
        "temporal_metrics": heldout_video_benchmark.get("temporal_metrics", {}),
        "video_count": len(videos),
        "positive_video_count": heldout_video_benchmark.get("positive_video_count", 0),
        "negative_video_count": heldout_video_benchmark.get("negative_video_count", 0),
        "frame_count": sum(int(video.get("frame_count", 0) or 0) for video in videos),
        "metrics": baseline_metrics,
        "score_distribution": score_distribution(score_pairs) if score_pairs else {"samples": 0},
        "binary_claim_allowed": heldout_video_benchmark.get("binary_claim_allowed", False),
        "heldout_video_benchmark": heldout_video_benchmark,
        "face_video_benchmark": face_video_benchmark,
        "videos": videos,
        "limitations": _report_limitations(plan, videos),
        "notes": [
            "Video score is the maximum of frame-level detector score and a local temporal residual baseline.",
            "High raw frame pixel scores are reported as diagnostic context, but are not used as standalone video-level evidence until calibrated on larger real-video negatives.",
            "The temporal residual baseline is heuristic and should be calibrated against real-video negatives before operational claims.",
            "Use temporal consistency, audio/lip-sync review, and held-out video benchmarks before making strong video-forensics claims.",
        ],
    }


def write_video_detection_report(path: Path | str, plan: dict[str, object], eval_payload: dict[str, object], *, threshold: int | None = None) -> dict[str, object]:
    payload = build_video_detection_report(plan, eval_payload, threshold=threshold)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def extract_video_frames(plan: dict[str, object], *, limit: int | None = None, timeout_seconds: float = 120.0) -> dict[str, object]:
    items = _plan_items(plan)
    selected_items = items if limit is None else items[:limit]
    needs_ffmpeg = any(_command_parts(item) for item in selected_items)
    if needs_ffmpeg and shutil.which("ffmpeg") is None:
        return {"version": "video-extract-results-v1", "results": [], "error": "ffmpeg is not installed"}
    results = []
    for item in selected_items:
        command = _command_parts(item)
        frame_dir = Path(str(item.get("frame_dir", "")))
        if not command:
            status = "preexisting_frames" if frame_dir.exists() else "missing_frame_command"
            results.append({"path": item.get("path", ""), "returncode": 0 if frame_dir.exists() else None, "status": status, "frame_dir": str(frame_dir)})
            continue
        frame_dir.mkdir(parents=True, exist_ok=True)
        try:
            completed = subprocess.run(command, check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            results.append({"path": item.get("path", ""), "returncode": None, "status": "timeout", "stderr": f"ffmpeg timed out after {timeout_seconds:g}s"})
            continue
        results.append({"path": item.get("path", ""), "returncode": completed.returncode, "status": "ok" if completed.returncode == 0 else "error", "stderr": completed.stderr[-2000:]})
    return {"version": "video-extract-results-v1", "results": results}


def _safe_frame_dir(root: Path, video_path: Path) -> str:
    if root.is_file():
        relative = Path(video_path.name)
        return "__".join(part.replace("/", "_").replace("\\", "_") for part in relative.with_suffix("").parts)
    try:
        relative = video_path.relative_to(root)
    except ValueError:
        relative = Path(video_path.name)
    return "__".join(part.replace("/", "_").replace("\\", "_") for part in relative.with_suffix("").parts)


def _video_metadata_for(root: Path, video_path: Path) -> dict[str, str]:
    label = _label_for(video_path, root)
    split = _split_for(video_path, root)
    source = _source_for(video_path, root, label, split)
    sidecar = _video_source_sidecar(video_path)
    sidecar_generator = _first_sidecar_value(sidecar, ("model", "tool", "generator", "provider"))
    generator = sidecar_generator or _generator_for(video_path, root, label, source)
    match = match_ai_source_profile(
        {
            "file.name": video_path.name,
            "file.relative_path": _relative_path(video_path, root),
            "dataset.source": source,
            "dataset.generator": generator,
            "dataset.label": label,
            **{f"sidecar.{key}": value for key, value in sidecar.items() if isinstance(value, str)},
        },
        media="video",
    )
    if label == "real":
        source_label, source_family, source_confidence = "real-camera", "real", "high"
    elif sidecar.get("source_label"):
        source_label = str(sidecar.get("source_label") or "")
        source_family = str(sidecar.get("source_family") or "video-generator")
        source_confidence = str(sidecar.get("source_confidence") or "high")
    elif match:
        source_label = str(match.get("key", ""))
        source_family = str(match.get("family", ""))
        source_confidence = str(match.get("confidence", "unknown"))
    elif is_positive_label(label) and generator and generator not in {"ai", "edited", "fake", "synthetic", "unknown-generator"}:
        source_label, source_family, source_confidence = _normalize_source_label(generator), "unmapped-generator", "medium"
    else:
        source_label, source_family, source_confidence = ("unknown-generator", "unknown-generator", "unknown") if is_positive_label(label) else ("", "", "unknown")
    return {
        "label": label,
        "split": split,
        "source": source,
        "generator": generator,
        "source_label": source_label,
        "source_family": source_family,
        "source_confidence": source_confidence,
    }


def _video_source_sidecar(video_path: Path) -> dict[str, str]:
    candidates = (
        video_path.with_suffix(video_path.suffix + ".source.json"),
        video_path.with_suffix(".source.json"),
    )
    for candidate in candidates:
        if not candidate.exists():
            continue
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        return {str(key): str(value) for key, value in payload.items() if value is not None and not isinstance(value, (dict, list))}
    return {}


def _face_regions_for(path: Path) -> list[dict[str, object]]:
    candidates = [path / "faces.json", path / "face_regions.json"] if path.is_dir() else [
        path.with_suffix(path.suffix + ".faces.json"),
        path.with_suffix(".faces.json"),
    ]
    for candidate in candidates:
        if not candidate.exists():
            continue
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        regions = _face_regions_payload(payload)
        if regions:
            return regions
    return []


def _face_regions_payload(payload: object) -> list[dict[str, object]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if not isinstance(payload, dict):
        return []
    for key in ("regions", "face_regions"):
        value = payload.get(key)
        if isinstance(value, list):
            return [row for row in value if isinstance(row, dict)]
    return []


def _first_sidecar_value(sidecar: dict[str, str], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = sidecar.get(key, "").strip()
        if value:
            return value
    return ""


def _normalize_source_label(value: str) -> str:
    return "-".join(part for part in value.strip().lower().replace("_", "-").replace(" ", "-").split("-") if part)


def _plan_items(plan: dict[str, object]) -> list[dict[str, object]]:
    items = plan.get("items", [])
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def _video_frame_source(item: dict[str, object]) -> str:
    source = str(item.get("source") or "unspecified").strip() or "unspecified"
    return source if source.startswith("video:") else f"video:{source}"


def _temporal_motion_signal(frame_dir: Path, *, max_side: int = 96, max_frames: int = 24) -> dict[str, object]:
    frame_paths = _sampled_frame_paths(frame_dir, max_frames=max_frames)
    if len(frame_paths) < 3:
        return {
            "model": VIDEO_TEMPORAL_MODEL_NAME,
            "available": False,
            "score": 0,
            "confidence": "unavailable",
            "frame_count": len(frame_paths),
            "limitations": ["Need at least three extracted frames for temporal residual analysis."],
        }

    loaded = []
    limitations = []
    for path in frame_paths:
        raster, load_limitations = _load_raster(path, max_side=max_side)
        if raster is None:
            limitations.extend(load_limitations)
            continue
        luminance = _luminance_values(raster)
        loaded.append(
            {
                "path": str(path),
                "luminance": luminance,
                "edge": _edge_values(luminance, raster.width, raster.height),
                "luma_mean": sum(luminance) / max(1, len(luminance)),
            }
        )
    if len(loaded) < 3:
        return {
            "model": VIDEO_TEMPORAL_MODEL_NAME,
            "available": False,
            "score": 0,
            "confidence": "unavailable",
            "frame_count": len(loaded),
            "limitations": limitations + ["Too few frames could be decoded for temporal residual analysis."],
        }

    luma_residuals = [_mean_abs_delta(loaded[index]["luminance"], loaded[index - 1]["luminance"]) for index in range(1, len(loaded))]
    edge_residuals = [_mean_abs_delta(loaded[index]["edge"], loaded[index - 1]["edge"]) for index in range(1, len(loaded))]
    edge_means = [sum(row["edge"]) / max(1, len(row["edge"])) for row in loaded]
    luma_means = [float(row["luma_mean"]) for row in loaded]
    luma_mean, luma_std = _basic_stats(luma_residuals)
    edge_mean, edge_std = _basic_stats(edge_residuals)
    global_luma_mean, global_luma_std = _basic_stats(luma_means)
    global_edge_mean, global_edge_std = _basic_stats(edge_means)
    luma_cv = _coefficient_of_variation(luma_mean, luma_std)
    edge_cv = _coefficient_of_variation(edge_mean, edge_std)
    global_luma_cv = _coefficient_of_variation(global_luma_mean, global_luma_std)
    global_edge_cv = _coefficient_of_variation(global_edge_mean, global_edge_std)

    score = 0
    signals: list[str] = []
    if 0.25 <= luma_mean <= 0.9 and edge_mean <= 1.2 and global_luma_cv <= 0.025 and global_edge_cv <= 0.045 and len(loaded) >= 5:
        score = max(score, 68)
        signals.append("near-static residual floor remains unnaturally uniform across sampled frames")
    if 1.0 <= luma_mean <= 3.5 and edge_cv <= 0.35 and global_luma_cv <= 0.030:
        score = max(score, 74)
        signals.append("low-motion residuals are unusually smooth across sampled frames")
    if 8.0 <= luma_mean <= 30.0 and luma_cv <= 0.12 and edge_cv <= 0.12:
        score = max(score, 72)
        signals.append("luma and edge residual trajectories are unusually compact")
    if luma_mean >= 20.0 and 8.0 <= edge_mean <= 25.0 and edge_cv <= 0.10:
        score = max(score, 70)
        signals.append("edge residuals stay locked while luma motion changes strongly")
    if luma_mean >= 30.0 and 14.0 <= edge_mean <= 25.0 and luma_cv <= 0.22 and edge_cv <= 0.20 and global_luma_cv >= 0.05:
        score = max(score, 67)
        signals.append("high-motion residual fields remain more coherent than expected")
    if 5.0 <= luma_mean <= 18.0 and global_luma_cv <= 0.006 and global_edge_cv <= 0.035:
        score = max(score, 69)
        signals.append("global brightness stays nearly fixed despite localized motion")
    if 8.0 <= luma_mean <= 20.0 and luma_cv <= 0.30 and global_edge_cv <= 0.03:
        score = max(score, 68)
        signals.append("edge-field statistics remain too stable for the amount of motion")
    if 8.0 <= luma_mean <= 14.0 and 5.0 <= edge_mean <= 9.5 and edge_cv <= 0.14 and global_luma_cv <= 0.025 and global_edge_cv <= 0.045:
        score = max(score, 67)
        signals.append("mid-motion residuals keep stable edge timing with limited global drift")

    confidence = "low"
    if score >= 72 and len(signals) >= 1:
        confidence = "medium"
    if score >= 76 and len(signals) >= 2:
        confidence = "high"
    metrics = {
        "luma_residual_mean": round(luma_mean, 4),
        "luma_residual_stddev": round(luma_std, 4),
        "luma_residual_cv": round(luma_cv, 4),
        "edge_residual_mean": round(edge_mean, 4),
        "edge_residual_stddev": round(edge_std, 4),
        "edge_residual_cv": round(edge_cv, 4),
        "global_luma_mean_cv": round(global_luma_cv, 4),
        "global_edge_mean_cv": round(global_edge_cv, 4),
    }
    return {
        "model": VIDEO_TEMPORAL_MODEL_NAME,
        "available": True,
        "score": score,
        "confidence": confidence if score else "low",
        "frame_count": len(loaded),
        "sampled_frame_count": len(frame_paths),
        "metrics": metrics,
        "signals": signals,
        "limitations": [
            "This is a local heuristic over extracted RGB frames, not a trained spatiotemporal neural detector.",
            "Tripod shots, animations, low motion, stabilization, or heavy compression can resemble some temporal generated-video signals.",
        ],
        "references": [
            "Detecting AI-Generated Videos with Spiking Neural Networks (MAST) motivates temporal residual cues.",
        ],
    }


def _sampled_frame_paths(frame_dir: Path, *, max_frames: int) -> list[Path]:
    if not frame_dir.exists() or not frame_dir.is_dir():
        return []
    frames = [path for path in sorted(frame_dir.iterdir(), key=lambda candidate: str(candidate)) if path.is_file() and path.suffix.lower() in IMAGE_DATASET_EXTENSIONS]
    if len(frames) <= max_frames:
        return frames
    step = (len(frames) - 1) / max(1, max_frames - 1)
    indexes = sorted({min(len(frames) - 1, int(round(index * step))) for index in range(max_frames)})
    return [frames[index] for index in indexes]


def _mean_abs_delta(left: object, right: object) -> float:
    left_values = list(left) if isinstance(left, list) else []
    right_values = list(right) if isinstance(right, list) else []
    count = min(len(left_values), len(right_values))
    if count < 1:
        return 0.0
    return sum(abs(float(left_values[index]) - float(right_values[index])) for index in range(count)) / count


def _coefficient_of_variation(mean: float, stddev: float) -> float:
    return stddev / max(1e-6, abs(mean))


def _manifest_summary(frame_root: Path, records: list[dict[str, object]]) -> dict[str, object]:
    splits: dict[str, int] = {}
    sources: dict[str, int] = {}
    source_labels: dict[str, int] = {}
    for record in records:
        split = str(record.get("split") or "unspecified")
        source = str(record.get("source") or "unspecified")
        source_label = str(record.get("source_label") or "")
        splits[split] = splits.get(split, 0) + 1
        sources[source] = sources.get(source, 0) + 1
        if source_label:
            source_labels[source_label] = source_labels.get(source_label, 0) + 1
    return {
        "root": str(frame_root),
        "total": len(records),
        "positive": sum(1 for record in records if is_positive_label(str(record.get("label") or "unknown"))),
        "negative": sum(1 for record in records if is_negative_label(str(record.get("label") or "unknown"))),
        "unknown": sum(1 for record in records if str(record.get("label") or "unknown") == "unknown"),
        "splits": dict(sorted(splits.items())),
        "sources": dict(sorted(sources.items())),
        "source_labels": dict(sorted(source_labels.items())),
    }


def _clip_sha256(item: dict[str, object]) -> str:
    path = Path(str(item.get("path") or ""))
    if path.is_file():
        return _file_sha256(path)
    frame_dir = Path(str(item.get("frame_dir") or ""))
    if not frame_dir.exists() or not frame_dir.is_dir():
        return ""
    digest = hashlib.sha256()
    matched = False
    for frame in sorted(frame_dir.iterdir(), key=lambda candidate: str(candidate)):
        if not frame.is_file() or frame.suffix.lower() not in IMAGE_DATASET_EXTENSIONS:
            continue
        frame_hash = _file_sha256(frame)
        if not frame_hash:
            continue
        digest.update(frame_hash.encode("ascii"))
        matched = True
    return digest.hexdigest() if matched else ""


def _original_container_manifest(item: dict[str, object]) -> dict[str, object]:
    metadata = _dict_value(item.get("video_metadata"))
    return {
        "path": str(item.get("path") or ""),
        "available": bool(metadata.get("available")),
        "size_bytes": _safe_int(item.get("size_bytes")),
        "sha256": _file_sha256(Path(str(item.get("path") or ""))),
        "metadata_anomalies": _string_values(item.get("metadata_anomalies")),
    }


def _frame_extraction_manifest(plan: dict[str, object], item: dict[str, object]) -> dict[str, object]:
    return {
        "input_mode": str(plan.get("input_mode") or VIDEO_FILE_INPUT_MODE),
        "frame_dir": str(item.get("frame_dir") or ""),
        "ffmpeg_command": _command_parts(item),
        "sample_every_seconds": plan.get("sample_every_seconds"),
        "max_frames_per_video": plan.get("max_frames_per_video"),
        "sampling_policy": item.get("sampling_policy", plan.get("sampling_policy", {})),
    }


def _manifest_sampling_coverage(plan: dict[str, object], item: dict[str, object], *, sampled_frame_count: int) -> dict[str, object]:
    policy = item.get("sampling_policy") if isinstance(item.get("sampling_policy"), dict) else plan.get("sampling_policy", {})
    return {
        "sampled_frame_count": sampled_frame_count,
        "max_frames_per_video": _safe_int(policy.get("max_frames_per_video") if isinstance(policy, dict) else plan.get("max_frames_per_video")),
        "sample_every_seconds": plan.get("sample_every_seconds"),
        "coverage_strategy": str(policy.get("coverage_strategy") or "") if isinstance(policy, dict) else "",
        "bounded": bool(policy.get("bounded")) if isinstance(policy, dict) else True,
    }


def _label_metadata(item: dict[str, object]) -> dict[str, object]:
    return {
        "label": str(item.get("label") or "unknown"),
        "split": str(item.get("split") or "unspecified"),
        "source": str(item.get("source") or "unspecified"),
        "generator": str(item.get("generator") or ""),
        "source_label": str(item.get("source_label") or ""),
        "source_family": str(item.get("source_family") or ""),
        "source_confidence": str(item.get("source_confidence") or "unknown"),
    }


def _safe_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _file_sha256(path: Path) -> str:
    try:
        with path.open("rb") as handle:
            digest = hashlib.sha256()
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
            return digest.hexdigest()
    except OSError:
        return ""


def _sampling_policy(sample_every_seconds: float, *, max_frames_per_video: int) -> dict[str, object]:
    return {
        "strategy": "fixed_interval_ffmpeg_fps",
        "seed": 1337,
        "min_sampled_frames": min(3, max(1, max_frames_per_video)),
        "coverage_strategy": "start_mid_end_when_available",
        "sample_every_seconds": sample_every_seconds,
        "max_frames_per_video": max_frames_per_video,
        "ffmpeg_filter": f"fps=1/{max(0.1, sample_every_seconds)}",
        "timestamp_formula": "timestamp_seconds=(video_frame_index-1)*sample_every_seconds",
        "bounded": True,
        "unsampled_range_limitations": [
            "bounded sampling cannot prove unobserved ranges of the source video",
            "operator must preserve start/mid/end coverage evidence for stronger claims",
        ],
    }


def _existing_frame_plan_items(
    root: Path,
    *,
    sample_every_seconds: float,
    max_frames_per_video: int,
    recursive: bool,
) -> list[VideoPlanItem]:
    frame_groups = _existing_frame_groups(root, recursive=recursive)
    items: list[VideoPlanItem] = []
    for frame_dir, frames in frame_groups:
        metadata = _frame_group_metadata(root, frame_dir)
        sampling_policy = _existing_frame_sampling_policy(
            sample_every_seconds=sample_every_seconds,
            max_frames_per_video=max_frames_per_video,
        )
        limitations = [
            "sampled_frame_coverage_insufficient_for_full_video_proof",
            "frame_directory_without_original_video_container",
            "Frame-directory fallback can support triage, but it cannot prove unsampled ranges of the original video.",
        ]
        items.append(
            VideoPlanItem(
                path=str(frame_dir),
                size_bytes=sum(_safe_size(frame) for frame in frames),
                frame_dir=str(frame_dir),
                ffmpeg_command=[],
                sampling_policy=sampling_policy,
                video_metadata={"available": False, "reason": EXISTING_FRAME_INPUT_MODE},
                metadata_anomalies=["metadata_unavailable_or_unreadable"],
                face_regions=_face_regions_for(frame_dir),
                limitations=limitations,
                **metadata,
            )
        )
    return items


def _existing_frame_sampling_policy(*, sample_every_seconds: float, max_frames_per_video: int) -> dict[str, object]:
    return {
        "strategy": EXISTING_FRAME_INPUT_MODE,
        "seed": 1337,
        "min_sampled_frames": min(3, max(1, max_frames_per_video)),
        "coverage_strategy": "start_mid_end_when_available",
        "sample_every_seconds": sample_every_seconds,
        "max_frames_per_video": max_frames_per_video,
        "bounded": True,
        "source": "pre_extracted_frame_directory",
        "unsampled_range_limitations": [
            "existing frame directories cannot prove omitted source-video ranges",
            "operator must document how frames covered the start, middle, and end of the clip",
        ],
    }


def _existing_frame_groups(root: Path, *, recursive: bool) -> list[tuple[Path, list[Path]]]:
    if root.is_file():
        return []
    iterator = root.rglob("*") if recursive else root.iterdir()
    by_parent: dict[Path, list[Path]] = {}
    for path in iterator:
        if not path.is_file() or path.suffix.lower() not in IMAGE_DATASET_EXTENSIONS:
            continue
        by_parent.setdefault(path.parent, []).append(path)
    return [
        (parent, sorted(frames, key=lambda candidate: str(candidate)))
        for parent, frames in sorted(by_parent.items(), key=lambda item: str(item[0]))
        if len(frames) >= 1
    ]


def _frame_group_metadata(root: Path, frame_dir: Path) -> dict[str, str]:
    label = _label_for(frame_dir, root)
    split = _split_for(frame_dir, root)
    source = _source_for(frame_dir, root, label, split)
    generator = _generator_for(frame_dir, root, label, source)
    if label == "real":
        source_label, source_family, source_confidence = "real-camera", "real", "high"
    elif is_positive_label(label):
        source_label = _normalize_source_label(generator) if generator else "unknown-video-generator"
        source_family = "video-generator"
        source_confidence = "medium"
    else:
        source_label, source_family, source_confidence = "", "", "unknown"
    return {
        "label": label,
        "split": split,
        "source": source,
        "generator": generator,
        "source_label": source_label,
        "source_family": source_family,
        "source_confidence": source_confidence,
    }


def _plan_claim_ceiling(*, input_mode: str, items: list[VideoPlanItem]) -> str:
    if input_mode == EXISTING_FRAME_INPUT_MODE or len(items) < 200:
        return VIDEO_SAMPLE_ONLY_CEILING
    return "L3"


def _plan_level_limitations(*, input_mode: str, items: list[VideoPlanItem]) -> list[str]:
    limitations = []
    if input_mode == EXISTING_FRAME_INPUT_MODE:
        limitations.extend(["frame_triage_only", "original_video_container_unavailable"])
    if len(items) < 200:
        limitations.append("video_sample_count_below_claim_threshold")
    return limitations


def _manifest_frame_root(plan: dict[str, object]) -> Path:
    if str(plan.get("input_mode") or "") == EXISTING_FRAME_INPUT_MODE:
        return Path(str(plan.get("root") or "."))
    return Path(str(plan.get("output_root") or "."))


def _default_video_source_dataset(plan: dict[str, object]) -> str:
    if str(plan.get("input_mode") or "") == EXISTING_FRAME_INPUT_MODE:
        return "video-frame-directory-fixture"
    return "local-video-frame-extraction"


def _metadata_anomalies(video_metadata: dict[str, object]) -> list[str]:
    anomalies: list[str] = []
    if not video_metadata.get("available"):
        anomalies.append("metadata_unavailable_or_unreadable")
    streams = video_metadata.get("streams", [])
    video_streams = [
        stream
        for stream in streams
        if isinstance(stream, dict) and str(stream.get("codec_type", "")).lower() == "video"
    ] if isinstance(streams, list) else []
    if video_metadata.get("available") and not video_streams:
        anomalies.append("no_video_stream_reported")
    format_payload = video_metadata.get("format", {}) if isinstance(video_metadata.get("format"), dict) else {}
    raw_tags = format_payload.get("tags") if isinstance(format_payload, dict) else None
    tag_values = raw_tags.values() if isinstance(raw_tags, dict) else []
    encoder = " ".join(str(value).lower() for value in tag_values)
    if any(marker in encoder for marker in ("lavf", "lavc", "ffmpeg", "adobe", "premiere", "after effects", "capcut", "handbrake")):
        anomalies.append("edit_or_transcode_tool_trace")
    return anomalies


def _plan_limitations(video_metadata: dict[str, object], metadata_anomalies: list[str]) -> list[str]:
    limitations = [
        "Video triage is based on bounded frame sampling, metadata inspection, optional profiles, and temporal heuristics.",
        "Single-frame evidence is not enough for a whole-video claim without the recorded sampling policy.",
    ]
    if not video_metadata.get("available"):
        limitations.append("Video metadata could not be read; codec/container support is unconfirmed until frames are extracted.")
    if "edit_or_transcode_tool_trace" in metadata_anomalies:
        limitations.append("Editing or transcoding traces can explain anomalies without proving generation or manipulation.")
    return limitations


def _group_eval_rows_by_video(plan: dict[str, object], rows: list[dict[str, object]]) -> dict[str, list[dict[str, object]]]:
    items = _plan_items(plan)
    groups = {str(item.get("frame_dir") or ""): [] for item in items}
    frame_dir_by_key = {
        _path_key(Path(frame_dir)): frame_dir
        for frame_dir in groups
        if frame_dir
    }
    frame_root = _manifest_frame_root(plan)
    for row in rows:
        row_path = Path(str(row.get("path") or ""))
        if not row_path.is_absolute():
            row_path = frame_root / row_path
        frame_dir_text = _matching_frame_dir(row_path, frame_dir_by_key)
        if frame_dir_text:
            groups.setdefault(frame_dir_text, []).append(row)
    return groups


def _matching_frame_dir(row_path: Path, frame_dir_by_key: dict[str, str]) -> str:
    for candidate in (row_path.parent, *row_path.parents):
        frame_dir = frame_dir_by_key.get(_path_key(candidate))
        if frame_dir:
            return frame_dir
    return ""


def _path_key(path: Path) -> str:
    return str(path.expanduser().absolute())


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except (OSError, ValueError):
        try:
            path.relative_to(parent)
            return True
        except ValueError:
            return False


def _score_summary(scores: list[int]) -> dict[str, float | int | None]:
    if not scores:
        return {"min": None, "mean": None, "p90": None, "max": None}
    ordered = sorted(scores)
    return {
        "min": ordered[0],
        "mean": sum(ordered) / len(ordered),
        "p90": _percentile(ordered, 0.90),
        "max": ordered[-1],
    }


def _percentile(values: list[int], fraction: float) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return float(values[0])
    position = (len(values) - 1) * fraction
    lower = int(position)
    upper = min(len(values) - 1, lower + 1)
    weight = position - lower
    return values[lower] * (1.0 - weight) + values[upper] * weight


def _row_frame_path(row: dict[str, object], frame_root: Path) -> Path:
    path = Path(str(row.get("path") or ""))
    return path if path.is_absolute() else frame_root / path


def _command_parts(item: dict[str, object]) -> list[str]:
    raw_command = item.get("ffmpeg_command")
    return [str(part) for part in raw_command] if isinstance(raw_command, list) else []


def _sampled_timestamps(rows: list[dict[str, object]], sample_every_seconds: float) -> list[float]:
    return [
        timestamp
        for timestamp in (_frame_timestamp(_frame_index_from_row(row), sample_every_seconds) for row in sorted(rows, key=_frame_index_from_row))
        if timestamp is not None
    ]


def _frame_hashes(rows: list[dict[str, object]], frame_root: Path) -> list[str]:
    hashes = []
    for row in sorted(rows, key=_frame_index_from_row):
        digest = _file_sha256(_row_frame_path(row, frame_root))
        if digest:
            hashes.append(digest)
    return hashes


def _profile_scores(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    scores = []
    for row in sorted(rows, key=_frame_index_from_row):
        external_score = row.get("external_model_score")
        if external_score is None:
            continue
        scores.append(
            {
                "path": str(row.get("path") or ""),
                "frame_index": _frame_index_from_row(row),
                "profile": str(
                    row.get("external_model_name")
                    or row.get("external_model")
                    or row.get("model")
                    or "external_model"
                ),
                "score": external_score,
                "source_attribution": str(row.get("source_attribution_label") or row.get("source_guess") or ""),
            }
        )
    return scores


def _metadata_lane(item: dict[str, object]) -> dict[str, object]:
    return {
        "lane": "metadata",
        "metadata": item.get("video_metadata", {}),
        "anomalies": _string_values(item.get("metadata_anomalies")),
    }


def _string_values(value: object) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []


def _audio_lip_sync_lane(item: dict[str, object]) -> dict[str, object]:
    return {
        "lane": "audio_lip_sync",
        "available": False,
        "status": "not_evaluated",
        "reason": "audio_lip_sync_requires_dedicated_audio_or_face_track_analysis",
        "hints": item.get("audio_lip_sync_hints", []),
    }


def _frame_pixel_lane(frame_pixel_scores: list[int], high_raw_pixel_score: int) -> dict[str, object]:
    return {
        "lane": "frame_pixel_scores",
        "available": bool(frame_pixel_scores),
        "max_pixel_score": max(frame_pixel_scores, default=0),
        "high_raw_pixel_score": high_raw_pixel_score,
        "used_for_video_claim": False,
    }


def _sampling_coverage(plan: dict[str, object], item: dict[str, object], rows: list[dict[str, object]]) -> dict[str, object]:
    policy = item.get("sampling_policy") if isinstance(item.get("sampling_policy"), dict) else plan.get("sampling_policy", {})
    max_frames = _safe_int(policy.get("max_frames_per_video") if isinstance(policy, dict) else plan.get("max_frames_per_video"))
    status = "no_frames" if not rows else "insufficient_for_full_video_proof"
    if str(plan.get("input_mode") or "") == VIDEO_FILE_INPUT_MODE and len(rows) >= max(1, max_frames) and max_frames >= DEFAULT_MAX_FRAMES_PER_VIDEO:
        status = "bounded_sample_review"
    return {
        "status": status,
        "sampled_frame_count": len(rows),
        "max_frames_per_video": max_frames,
        "sample_every_seconds": plan.get("sample_every_seconds"),
        "frame_triage_only": status != "complete_video_coverage",
        "claim_ceiling": VIDEO_SAMPLE_ONLY_CEILING,
    }


def _video_item_claim_ceiling(plan: dict[str, object], *, sampling_coverage: dict[str, object]) -> str:
    plan_ceiling = str(plan.get("claim_ceiling") or VIDEO_SAMPLE_ONLY_CEILING)
    if str(sampling_coverage.get("status") or "") in {"no_frames", "insufficient_for_full_video_proof", "bounded_sample_review"}:
        return VIDEO_SAMPLE_ONLY_CEILING
    return plan_ceiling


def _report_claim_ceiling(plan: dict[str, object], videos: list[dict[str, object]]) -> str:
    if not videos:
        return "unsupported"
    if any(str(video.get("claim_ceiling") or "") == VIDEO_SAMPLE_ONLY_CEILING for video in videos):
        return VIDEO_SAMPLE_ONLY_CEILING
    return str(plan.get("claim_ceiling") or VIDEO_SAMPLE_ONLY_CEILING)


def _report_sampling_coverage(videos: list[dict[str, object]]) -> dict[str, object]:
    return {
        "video_count": len(videos),
        "sampled_frame_count": sum(_safe_int(video.get("frame_count")) for video in videos),
        "status_counts": _count_strings(str(_dict_value(video.get("sampling_coverage")).get("status") or "unknown") for video in videos),
    }


def _report_limitations(plan: dict[str, object], videos: list[dict[str, object]]) -> list[str]:
    raw_limitations = plan.get("limitations")
    limitations = [str(value) for value in raw_limitations] if isinstance(raw_limitations, list) else []
    if any(bool(_dict_value(video.get("sampling_coverage")).get("frame_triage_only")) for video in videos):
        limitations.append("frame_triage_only")
        limitations.append("sampled_frame_coverage_insufficient_for_full_video_proof")
    return list(dict.fromkeys(limitations))


def _video_limitations(
    item: dict[str, object],
    rows: list[dict[str, object]],
    temporal_motion: dict[str, object],
    *,
    sampling_coverage: dict[str, object],
) -> list[str]:
    raw_limitations = item.get("limitations")
    limitations = [str(value) for value in raw_limitations] if isinstance(raw_limitations, list) else []
    if not rows:
        limitations.append("No extracted frames were available; the video is unsupported for detector scoring until readable frames exist.")
    if str(sampling_coverage.get("status") or "") != "complete_video_coverage":
        limitations.append("sampled_frame_coverage_insufficient_for_full_video_proof")
    raw_temporal_limitations = temporal_motion.get("limitations")
    if isinstance(raw_temporal_limitations, list):
        limitations.extend(str(value) for value in raw_temporal_limitations)
    return list(dict.fromkeys(limitations))


def _video_evidence_class(item: dict[str, object], predicted: str, metadata_anomalies: list[str]) -> str:
    if predicted == "unsupported":
        return "unsupported"
    label = str(item.get("label") or "unknown")
    if is_positive_label(label) and predicted == "real":
        return "known_ai_below_threshold"
    if is_negative_label(label) and predicted == "ai":
        return "real_video_flagged"
    descriptor = " ".join(
        str(item.get(key) or "").lower()
        for key in ("source", "generator", "source_label", "source_family", "path")
    )
    if "reenact" in descriptor:
        return "reenactment"
    if any(marker in descriptor for marker in ("face-swap", "faceswap", "faceforensics", "celeb-df", "dfdc", "deepfakebench")):
        return "face_swap"
    if predicted == "real":
        if "edit_or_transcode_tool_trace" in metadata_anomalies:
            return "edit_transcode_anomaly"
        return "real_video"
    if "edit_or_transcode_tool_trace" in metadata_anomalies:
        return "edit_transcode_anomaly"
    return "generated_video" if predicted == "ai" else "unsupported"


def _top_frames(
    rows: list[dict[str, object]],
    *,
    sample_every_seconds: float = 0.0,
    frame_root: Path,
    limit: int = 5,
) -> list[dict[str, object]]:
    top = sorted(rows, key=lambda row: _safe_int(row.get("score")), reverse=True)[:limit]
    items = []
    for row in top:
        frame_index = _frame_index_from_row(row)
        frame_path = _row_frame_path(row, frame_root)
        items.append(
            {
                "path": str(row.get("path") or ""),
                "frame_index": frame_index,
                "timestamp_seconds": _frame_timestamp(frame_index, sample_every_seconds),
                "frame_sha256": _file_sha256(frame_path),
                "score": _safe_int(row.get("score")),
                "source_guess": str(row.get("source_guess") or ""),
                "external_model_score": row.get("external_model_score"),
                "pixel_score": row.get("pixel_score"),
            }
        )
    return items


def _timeline_summary(rows: list[dict[str, object]], threshold: int, sample_every_seconds: float) -> dict[str, object]:
    ordered = sorted(rows, key=lambda row: (_frame_index_from_row(row), str(row.get("path") or "")))
    suspicious = [row for row in ordered if _safe_int(row.get("score")) >= threshold]
    scores = sorted((_safe_int(row.get("score")) for row in ordered), reverse=True)
    segments: list[dict[str, object]] = []
    current: list[dict[str, object]] = []
    last_index: int | None = None
    for row in suspicious:
        index = _frame_index_from_row(row)
        if current and last_index is not None and index != last_index + 1:
            segments.append(_segment_summary(current, sample_every_seconds))
            current = []
        current.append(row)
        last_index = index
    if current:
        segments.append(_segment_summary(current, sample_every_seconds))
    top_k = scores[: min(3, len(scores))]
    return {
        "top_k_mean_score": round(sum(top_k) / len(top_k), 2) if top_k else None,
        "suspicious_frame_count": len(suspicious),
        "suspicious_segment_count": len(segments),
        "longest_suspicious_run": max((_safe_int(segment.get("frame_count")) for segment in segments), default=0),
        "first_suspicious_timestamp_seconds": segments[0]["start_seconds"] if segments else None,
        "segments": segments[:10],
    }


def _segment_summary(rows: list[dict[str, object]], sample_every_seconds: float) -> dict[str, object]:
    indices = [_frame_index_from_row(row) for row in rows]
    scores = [_safe_int(row.get("score")) for row in rows]
    start = min(indices) if indices else 0
    end = max(indices) if indices else 0
    return {
        "start_frame": start,
        "end_frame": end,
        "frame_count": len(rows),
        "start_seconds": _frame_timestamp(start, sample_every_seconds),
        "end_seconds": _frame_timestamp(end, sample_every_seconds),
        "max_score": max(scores) if scores else 0,
        "mean_score": round(sum(scores) / len(scores), 2) if scores else 0,
    }


def _frame_index_from_row(row: dict[str, object]) -> int:
    explicit = row.get("video_frame_index")
    value = _safe_int(explicit)
    if value > 0:
        return value
    path = Path(str(row.get("path") or ""))
    match = re.search(r"(?:frame|shot|img|image)?[-_]?(\d{3,})(?=\D*$)", path.stem, flags=re.IGNORECASE)
    return int(match.group(1)) if match else 0


def _frame_timestamp(frame_index: int, sample_every_seconds: float) -> float | None:
    if frame_index <= 0 or sample_every_seconds <= 0:
        return None
    return round((frame_index - 1) * sample_every_seconds, 3)


def _optional_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _clamped_threshold(value: object) -> int:
    number = _optional_float(value)
    if number is None:
        return DEFAULT_THRESHOLD
    return max(0, min(101, int(round(number))))


def _safe_int(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(round(value))
    if isinstance(value, str):
        try:
            return int(round(float(value)))
        except ValueError:
            return default
    return default


def _dict_value(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _count_strings(values: Iterable[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))
