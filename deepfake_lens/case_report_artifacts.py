from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class CaseReportArtifactPaths:
    scan: Path
    video_plan: Path
    video_manifest: Path
    video_scan: Path
    video_eval: Path
    video_report: Path
    audio_report: Path
    repro: Path
    frame_root: Path
    heatmap_root: Path
    original_media_root: Path


def build_case_report_artifact_paths(artifact_root: Path) -> CaseReportArtifactPaths:
    return CaseReportArtifactPaths(
        scan=artifact_root / "scan.json",
        video_plan=artifact_root / "video-plan.json",
        video_manifest=artifact_root / "video-frame-manifest.json",
        video_scan=artifact_root / "video-frame-scan.json",
        video_eval=artifact_root / "video-frame-eval.json",
        video_report=artifact_root / "video-report.json",
        audio_report=artifact_root / "audio-report.json",
        repro=artifact_root / "repro.json",
        frame_root=artifact_root / "frames",
        heatmap_root=artifact_root / "heatmaps",
        original_media_root=artifact_root / "original-media",
    )
