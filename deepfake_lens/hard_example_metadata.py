from __future__ import annotations

from typing import Final

from .hard_example_rows import dict_rows, media_type, mapping, strings

IMAGE_TRANSFORMS: Final[tuple[str, ...]] = (
    "jpeg_q95",
    "jpeg_q75",
    "resize_75",
    "resize_50",
    "center_crop_90",
    "gaussian_blur_light",
    "screenshot",
    "social_recompress",
)
VIDEO_TRANSFORMS: Final[tuple[str, ...]] = (
    "scene_cut",
    "frame_drop",
    "low_fps",
    "h264_compression",
    "social_recompress",
    "face_swap",
)
AUDIO_TRANSFORMS: Final[tuple[str, ...]] = (
    "room_replay",
    "phone_replay",
    "codec_compression",
    "background_noise",
    "reverb",
    "speed_shift",
)
TRANSFORMS_BY_MEDIA_TYPE: Final[dict[str, tuple[str, ...]]] = {
    "image": IMAGE_TRANSFORMS,
    "video": VIDEO_TRANSFORMS,
    "audio": AUDIO_TRANSFORMS,
}


def source_citation(row: dict[str, object], fallback: str = "") -> str:
    for key in ("source_citation", "dataset_citation", "citation", "url", "source_url"):
        value = str(row.get(key, "")).strip()
        if value:
            return value
    return fallback


def failure_reason(row: dict[str, object], fallback: str) -> str:
    for key in ("failure_reason", "failure_class", "hard_class", "reason", "type"):
        value = str(row.get(key, "")).strip()
        if value:
            return value
    return fallback


def transform_history(row: dict[str, object], media_type_name: str) -> list[dict[str, object]]:
    direct = row.get("transform_history")
    direct_rows = dict_rows(direct)
    if direct_rows:
        return [_history_row(value=str(item.get("transform", item.get("name", ""))), source="row") for item in direct_rows]
    direct_strings = strings(direct)
    if direct_strings:
        return [_history_row(value=item, source="row") for item in direct_strings]
    inferred = _inferred_transforms(row, media_type_name)
    return [_history_row(value=item, source="path_or_media_type") for item in inferred]


def robustness_transform_plan(items: list[dict[str, object]]) -> dict[str, object]:
    present = {media_type(str(item.get("path", ""))) if not item.get("media_type") else str(item["media_type"]) for item in items}
    missing = [name for name in TRANSFORMS_BY_MEDIA_TYPE if name not in present]
    return {
        "version": "hard-regression-robustness-transform-plan-v1",
        "transforms_by_media_type": {key: list(values) for key, values in TRANSFORMS_BY_MEDIA_TYPE.items()},
        "coverage": {key: key in present for key in TRANSFORMS_BY_MEDIA_TYPE},
        "missing_modalities": missing,
        "requirement": "Hard-regression profiles must run modality-appropriate transforms before readiness can increase.",
    }


def _history_row(*, value: str, source: str) -> dict[str, object]:
    transform = value.strip() or "original"
    return {"transform": transform, "source": source}


def _inferred_transforms(row: dict[str, object], media_type_name: str) -> list[str]:
    path = str(row.get("path", "")).lower()
    direct = str(row.get("transform", row.get("augmentation", ""))).strip()
    if direct:
        return [direct]
    markers = TRANSFORMS_BY_MEDIA_TYPE.get(media_type_name, ())
    inferred = [marker for marker in markers if marker in path]
    if inferred:
        return inferred
    metadata = mapping(row.get("metadata"))
    metadata_transform = str(metadata.get("transform", "")).strip()
    return [metadata_transform] if metadata_transform else ["original"]
