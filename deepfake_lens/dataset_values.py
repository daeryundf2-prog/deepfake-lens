from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from pathlib import Path

from .dataset_types import (NEGATIVE_LABEL_PARTS, POSITIVE_LABEL_PARTS, SPLIT_NAMES)

def is_positive_label(label: str) -> bool:
    return label in {"ai", "edited"}


def is_negative_label(label: str) -> bool:
    return label == "real"


def _all_media_meet_threshold(by_media_type: Mapping[object, object], threshold: Mapping[str, object]) -> bool:
    positive_threshold = _count_value(threshold.get("positive"))
    negative_threshold = _count_value(threshold.get("negative"))
    for counts in by_media_type.values():
        if not isinstance(counts, dict):
            return False
        held_out = counts.get("held-out")
        if not isinstance(held_out, dict):
            return False
        if _count_value(held_out.get("positive")) < positive_threshold:
            return False
        if _count_value(held_out.get("negative")) < negative_threshold:
            return False
    return True


def _label_bucket(label: str) -> str:
    if is_positive_label(label):
        return "positive"
    if is_negative_label(label):
        return "negative"
    return "unknown"


def _canonical_media_type(value: str) -> str:
    lowered = _normalized_part(value)
    aliases = {"images": "image", "img": "image", "videos": "video", "vid": "video", "audios": "audio", "speech": "audio", "texts": "text"}
    return aliases.get(lowered, lowered)


def _bool_value(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y"}
    return False


def _split_allowed_uses(row: dict[str, object]) -> list[str]:
    values: list[str] = []
    for key in ("allowed_use", "allowed_uses", "intended_use", "intended_uses", "purpose", "purposes"):
        raw_value = row.get(key)
        if isinstance(raw_value, list):
            values.extend(str(item) for item in raw_value)
        elif raw_value is not None:
            values.extend(str(raw_value).replace(";", ",").split(","))
    return [_canonical_split_use(value) for value in values if _canonical_split_use(value)]


def _canonical_split_use(value: str) -> str:
    normalized = _normalized_part(value)
    aliases = {
        "hard-example-mining": "hard_example_mining",
        "hard-examples": "hard_example_mining",
        "threshold-tuning": "threshold_tuning",
        "threshold-calibration": "threshold_tuning",
        "calibration": "threshold_tuning",
        "model-selection": "model_selection",
        "train": "training",
    }
    return aliases.get(normalized, normalized.replace("-", "_"))


def _count_value(value: object) -> int:
    return value if isinstance(value, int) else 0


def _commercial_split(value: str) -> str:
    lowered = _normalized_part(value)
    if lowered in {"val", "valid", "validation", "calibration", "calibrate"}:
        return "calibration"
    if lowered in {"test", "held-out", "heldout", "holdout", "held-out-test"}:
        return "held-out"
    if lowered in {"regression", "hard", "hard-example", "hard-examples", "hard-regression"}:
        return "hard-regression"
    if lowered in {"hidden-final", "hidden_final", "hidden", "final-hidden"}:
        return "hidden-final"
    if lowered == "train":
        return "train"
    return "unspecified"


def _canonical_label(value: str) -> str:
    lowered = _normalized_part(value)
    if lowered in POSITIVE_LABEL_PARTS:
        return "edited" if lowered == "edited" else "ai"
    if lowered in NEGATIVE_LABEL_PARTS:
        return "real"
    return "unknown"


def _canonical_split(value: str) -> str:
    normalized = _normalized_part(value)
    if normalized in {"held-out", "heldout", "holdout", "held-out-test"}:
        return "held-out"
    if normalized in {"calibration", "calibrate"}:
        return "calibration"
    if normalized in {"regression", "hard", "hard-example", "hard-examples", "hard-regression"}:
        return "hard-regression"
    if normalized in {"hidden-final", "hidden", "final-hidden"}:
        return "hidden-final"
    if normalized in {"valid", "validation"}:
        return "val"
    if normalized in {"labeled-test", "labelled-test", "public-test", "test-set"}:
        return "test"
    return normalized if normalized in SPLIT_NAMES else "unspecified"


def _optional_int(value: object) -> int | None:
    if value is None or value == "":
        return None
    if not isinstance(value, int | float | str):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _optional_str(value: object) -> str:
    return str(value).strip() if value is not None else ""


def _looks_like_sha256(value: str) -> bool:
    return len(value) == 64 and all(character in "0123456789abcdefABCDEF" for character in value)


def _canonical_confidence(value: str) -> str:
    lowered = value.strip().lower()
    return lowered if lowered in {"high", "medium", "low", "unknown"} else "unknown"


def _normalized_part(value: object) -> str:
    text = str(value).strip().lower()
    text = text.replace("_", "-").replace(" ", "-")
    return re.sub(r"-+", "-", text).strip("-")


def _label_part_index(parts: tuple[str, ...]) -> int | None:
    for index, part in enumerate(parts):
        if _normalized_part(part) in POSITIVE_LABEL_PARTS | NEGATIVE_LABEL_PARTS:
            return index
    return None


def _first_meaningful_part(parts: Iterable[str]) -> str:
    for part in parts:
        value = str(part).strip()
        if value and not _is_dataset_control_part(_normalized_part(value)):
            return value
    return ""


def _is_dataset_control_part(part: str) -> bool:
    return part in POSITIVE_LABEL_PARTS | NEGATIVE_LABEL_PARTS | SPLIT_NAMES | {"valid", "validation", "unspecified"}


def _looks_like_synthbuster(root: Path) -> bool:
    return "synthbuster" in str(root).lower()
