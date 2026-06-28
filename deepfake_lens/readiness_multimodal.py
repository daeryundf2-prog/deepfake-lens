from __future__ import annotations

from typing import Final

from .json_types import object_rows, object_value


CLAIMABLE_DETECTOR_STATUSES: Final = frozenset({"L3", "L4"})


def multimodal_ready(
    modality_readiness: dict[str, dict[str, object]],
    unsupported_lanes: list[dict[str, object]],
) -> bool:
    unsupported = {str(item.get("lane", "")) for item in object_rows(unsupported_lanes)}
    if "audio triage" in unsupported or "video frame triage" in unsupported:
        return False
    return _claimable_detector_lane(modality_readiness, "audio") and _claimable_detector_lane(modality_readiness, "video")


def _claimable_detector_lane(modality_readiness: dict[str, dict[str, object]], name: str) -> bool:
    status = str(object_value(modality_readiness.get(name)).get("status", ""))
    return status in CLAIMABLE_DETECTOR_STATUSES
