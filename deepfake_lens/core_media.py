from __future__ import annotations

from pathlib import Path

from .audio import DEFAULT_MAX_ANALYSIS_SECONDS, SUPPORTED_AUDIO_EXTENSIONS, analyze_audio_file
from .core_analyzers import analyze_audio_forensics, analyze_image_metadata, analyze_video_forensics
from .core_metadata import _flatten_audio_metadata, _heatmap_path_for, _image_context_metadata, _read_ocr_sidecar, read_image_metadata
from .core_models import DEFAULT_METADATA_BYTES, DEFAULT_TEXT_BYTES, SUPPORTED_IMAGE_EXTENSIONS, SUPPORTED_TEXT_EXTENSIONS, SUPPORTED_VIDEO_EXTENSIONS, ScanItem
from .core_paths import _display_path, _read_prefix
from .core_text import analyze_text
from .forensics import build_file_integrity, build_software_traces, build_timeline_consistency, build_video_metadata, flatten_video_metadata
from .model_adapter import analyze_external_model
from .pixel import DEFAULT_PIXEL_MAX_SIDE, analyze_image_pixels
from .provenance import inspect_content_provenance


def _kind_for_path(path: Path) -> str:
    extension = path.suffix.lower()
    if extension in SUPPORTED_TEXT_EXTENSIONS:
        return "text"
    if extension in SUPPORTED_IMAGE_EXTENSIONS:
        return "image"
    if extension in SUPPORTED_AUDIO_EXTENSIONS:
        return "audio"
    if extension in SUPPORTED_VIDEO_EXTENSIONS:
        return "video"
    return "unsupported"


def analyze_file(
    path: Path | str,
    *,
    root: Path | None = None,
    text_bytes: int = DEFAULT_TEXT_BYTES,
    metadata_bytes: int = DEFAULT_METADATA_BYTES,
    pixel_mode: str = "off",
    pixel_max_side: int = DEFAULT_PIXEL_MAX_SIDE,
    heatmaps: bool = False,
    heatmap_dir: Path | None = None,
    model_path: Path | None = None,
    include_path_context: bool = True,
    audio_max_analysis_seconds: float = DEFAULT_MAX_ANALYSIS_SECONDS,
) -> ScanItem:
    file_path = Path(path)
    display_path = _display_path(file_path, root=root)
    try:
        size = file_path.stat().st_size
    except OSError as exc:
        return ScanItem(display_path, file_path.name, "unknown", "failed", 0, error=str(exc))
    extension = file_path.suffix.lower()

    if extension in SUPPORTED_TEXT_EXTENSIONS:
        try:
            text = _read_prefix(file_path, text_bytes).decode("utf-8", errors="replace")
            return ScanItem(display_path, file_path.name, "text", "analyzed", size, analyze_text(text))
        except OSError as exc:
            return ScanItem(display_path, file_path.name, "text", "failed", size, error=str(exc))

    if extension in SUPPORTED_IMAGE_EXTENSIONS:
        try:
            metadata, dimensions = read_image_metadata(file_path, metadata_bytes=metadata_bytes)
            metadata.update(_image_context_metadata(file_path, root=root, include_path_context=include_path_context))
            content_provenance = inspect_content_provenance(file_path, metadata=metadata, metadata_bytes=metadata_bytes)
            file_integrity = build_file_integrity(file_path)
            timeline_consistency = build_timeline_consistency(file_path, metadata=metadata, content_provenance=content_provenance)
            software_traces = build_software_traces(metadata)
            pixel_analysis = None
            if pixel_mode != "off":
                pixel_analysis = analyze_image_pixels(
                    file_path,
                    mode=pixel_mode,
                    max_side=pixel_max_side,
                    heatmap_path=_heatmap_path_for(file_path, root=root, heatmap_dir=heatmap_dir) if heatmaps else None,
                )
            model_analysis = analyze_external_model(file_path, model_path)
            result = analyze_image_metadata(
                metadata,
                dimensions=dimensions,
                pixel_analysis=pixel_analysis,
                model_analysis=model_analysis,
                ocr_text_analysis=_read_ocr_sidecar(file_path),
                content_provenance=content_provenance,
                file_integrity=file_integrity,
                timeline_consistency=timeline_consistency,
                software_traces=software_traces,
            )
            return ScanItem(display_path, file_path.name, "image", "analyzed", size, result)
        except OSError as exc:
            return ScanItem(display_path, file_path.name, "image", "failed", size, error=str(exc))

    if extension in SUPPORTED_AUDIO_EXTENSIONS:
        try:
            audio_analysis = analyze_audio_file(file_path, model_path=model_path, max_analysis_seconds=audio_max_analysis_seconds)
            metadata = _image_context_metadata(file_path, root=root, include_path_context=include_path_context)
            raw_audio_metadata = audio_analysis.get("metadata")
            audio_metadata = {str(key): value for key, value in raw_audio_metadata.items()} if isinstance(raw_audio_metadata, dict) else {}
            metadata.update(_flatten_audio_metadata(audio_metadata))
            file_integrity = build_file_integrity(file_path)
            timeline_consistency = build_timeline_consistency(file_path, metadata=metadata)
            software_traces = build_software_traces(metadata)
            result = analyze_audio_forensics(
                audio_analysis,
                metadata=metadata,
                file_integrity=file_integrity,
                timeline_consistency=timeline_consistency,
                software_traces=software_traces,
            )
            return ScanItem(display_path, file_path.name, "audio", "analyzed", size, result)
        except OSError as exc:
            return ScanItem(display_path, file_path.name, "audio", "failed", size, error=str(exc))

    if extension in SUPPORTED_VIDEO_EXTENSIONS:
        try:
            video_metadata = build_video_metadata(file_path)
            metadata = _image_context_metadata(file_path, root=root, include_path_context=include_path_context)
            metadata.update(flatten_video_metadata(video_metadata))
            content_provenance = inspect_content_provenance(file_path, metadata=metadata, metadata_bytes=metadata_bytes)
            file_integrity = build_file_integrity(file_path)
            timeline_consistency = build_timeline_consistency(file_path, metadata=metadata, video_metadata=video_metadata, content_provenance=content_provenance)
            software_traces = build_software_traces(metadata, video_metadata)
            result = analyze_video_forensics(
                metadata,
                video_metadata=video_metadata,
                content_provenance=content_provenance,
                file_integrity=file_integrity,
                timeline_consistency=timeline_consistency,
                software_traces=software_traces,
            )
            return ScanItem(display_path, file_path.name, "video", "analyzed", size, result)
        except OSError as exc:
            return ScanItem(display_path, file_path.name, "video", "failed", size, error=str(exc))

    return ScanItem(display_path, file_path.name, "unsupported", "unsupported", size, error="지원 형식이 아닙니다.")
