from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from .json_types import JsonObject, object_value


BLOCKING_SPLITS: Final = {"train", "calibration", "held-out", "hard-regression", "hidden-final"}
ATTRIBUTION_TASKS: Final = {"attribution", "source_attribution", "source-attribution", "generator_attribution", "generator-attribution"}


@dataclass(frozen=True, slots=True)
class LeakageCategory:
    name: str
    code: str
    fields: tuple[str, ...]


VIDEO_FRAME_CATEGORY: Final = LeakageCategory(
    name="video_frame",
    code="video_frame_split_leakage",
    fields=("source_video_id", "video_id", "media_container_sha256", "frame_cluster_id", "parent_media_id", "extraction_source"),
)
PROMPT_BATCH_CATEGORY: Final = LeakageCategory(
    name="prompt_batch",
    code="prompt_batch_split_leakage",
    fields=("prompt_id", "project_id", "export_batch_id", "generation_batch_id"),
)
SPEAKER_CATEGORY: Final = LeakageCategory(
    name="speaker",
    code="speaker_split_leakage",
    fields=("speaker_id", "voice_id"),
)
SOURCE_FAMILY_CATEGORY: Final = LeakageCategory(
    name="source_family",
    code="source_family_split_leakage",
    fields=("source_family", "generator", "source_label"),
)


def build_manifest_leakage_report(
    records: list[JsonObject],
    *,
    exact_blockers: list[JsonObject],
    perceptual_blockers: list[JsonObject],
) -> tuple[JsonObject, list[JsonObject]]:
    blockers = [
        *_category_blockers(records, VIDEO_FRAME_CATEGORY, skip_evaluation_only=True),
        *_category_blockers(records, PROMPT_BATCH_CATEGORY, skip_evaluation_only=False),
        *_category_blockers(records, SPEAKER_CATEGORY, skip_evaluation_only=False),
        *_source_family_blockers(records),
    ]
    report: JsonObject = {
        "exact": _category_report(exact_blockers),
        "perceptual": _category_report(perceptual_blockers),
        "video_frame": _category_report([blocker for blocker in blockers if blocker.get("code") == VIDEO_FRAME_CATEGORY.code]),
        "prompt_batch": _category_report([blocker for blocker in blockers if blocker.get("code") == PROMPT_BATCH_CATEGORY.code]),
        "speaker": _category_report([blocker for blocker in blockers if blocker.get("code") == SPEAKER_CATEGORY.code]),
        "source_family": _category_report([blocker for blocker in blockers if blocker.get("code") == SOURCE_FAMILY_CATEGORY.code]),
    }
    return report, blockers


def split_validation_balance_summary(records: list[JsonObject]) -> JsonObject:
    by_split: dict[str, dict[str, int]] = {}
    source_labels: dict[str, int] = {}
    source_datasets: dict[str, int] = {}
    for record in records:
        split = str(record["split"])
        label = str(record["label"])
        split_counts = by_split.setdefault(split, {"total": 0, "positive": 0, "negative": 0, "unknown": 0})
        split_counts["total"] += 1
        split_counts[_label_bucket(label)] += 1
        source_label = str(record["source_label"] or "unspecified")
        source_labels[source_label] = source_labels.get(source_label, 0) + 1
        source_dataset = str(record["source_dataset"] or "unspecified")
        source_datasets[source_dataset] = source_datasets.get(source_dataset, 0) + 1
    blocker_codes = _balance_blocker_codes(by_split)
    return {
        "status": "pass" if not blocker_codes else "fail",
        "blocker_codes": blocker_codes,
        "by_split": dict(sorted(by_split.items())),
        "source_labels": dict(sorted(source_labels.items())),
        "source_datasets": dict(sorted(source_datasets.items())),
    }


def split_validation_calibration_readiness(sample_counts: JsonObject) -> JsonObject:
    blockers: list[str] = []
    by_media_type = object_value(sample_counts.get("by_media_type"))
    if not by_media_type:
        blockers.append("no labeled media is available for binary threshold calibration")
    else:
        for media_type, raw_counts in sorted(by_media_type.items()):
            counts = object_value(raw_counts)
            if _count_value(counts.get("positive")) == 0:
                blockers.append(f"{media_type} has no positive samples")
            if _count_value(counts.get("negative")) == 0:
                blockers.append(f"{media_type} has no negative samples")
            calibration = object_value(counts.get("calibration"))
            if not calibration:
                blockers.append(f"{media_type} is missing an explicit calibration split")
            else:
                if _count_value(calibration.get("positive")) == 0:
                    blockers.append(f"{media_type} calibration split has no positive samples")
                if _count_value(calibration.get("negative")) == 0:
                    blockers.append(f"{media_type} calibration split has no negative samples")
    return {
        "binary_threshold_calibration_allowed": not blockers,
        "status": "pass" if not blockers else "blocked",
        "blockers": blockers,
        "policy": "Binary threshold calibration requires explicit calibration data with positive and negative labels.",
    }


def _category_blockers(records: list[JsonObject], category: LeakageCategory, *, skip_evaluation_only: bool) -> list[JsonObject]:
    blockers: list[JsonObject] = []
    for field in category.fields:
        for value, members in _group_by_field(records, field).items():
            splits = _blocking_splits(members)
            if len(splits) <= 1:
                continue
            if skip_evaluation_only and _all_evaluation_only(members):
                continue
            blockers.append(_blocker(category.code, field, value, members, splits))
    return blockers


def _source_family_blockers(records: list[JsonObject]) -> list[JsonObject]:
    if not _source_family_policy_applies(records):
        return []
    if any(_bool(record.get("allow_source_family_split_leakage")) for record in records):
        return []
    return _category_blockers(records, SOURCE_FAMILY_CATEGORY, skip_evaluation_only=False)


def _source_family_policy_applies(records: list[JsonObject]) -> bool:
    return any(_text(record.get("task") or record.get("evaluation_task") or record.get("benchmark_task")) in ATTRIBUTION_TASKS for record in records)


def _group_by_field(records: list[JsonObject], field: str) -> dict[str, list[JsonObject]]:
    groups: dict[str, list[JsonObject]] = {}
    for record in records:
        value = _text(record.get(field))
        if value:
            groups.setdefault(value, []).append(record)
    return {value: members for value, members in groups.items() if len(members) > 1}


def _blocking_splits(records: list[JsonObject]) -> list[str]:
    return sorted({split for record in records if (split := _text(record.get("split"))) in BLOCKING_SPLITS})


def _all_evaluation_only(records: list[JsonObject]) -> bool:
    return all(_bool(record.get("evaluation_only")) or _bool(record.get("test_only")) for record in records)


def _blocker(code: str, field: str, value: str, records: list[JsonObject], splits: list[str]) -> JsonObject:
    return {
        "code": code,
        "field": field,
        "value": value,
        "splits": splits,
        "paths": [_text(record.get("path")) for record in records],
    }


def _category_report(blockers: list[JsonObject]) -> JsonObject:
    return {
        "status": "fail" if blockers else "pass",
        "blocker_codes": sorted({str(blocker.get("code", "")) for blocker in blockers if blocker.get("code")}),
        "blockers": blockers,
    }


def _label_bucket(label: str) -> str:
    normalized = label.strip().lower()
    if normalized in {"ai", "fake", "synthetic", "generated", "edited", "deepfake", "spoof"}:
        return "positive"
    if normalized in {"real", "human", "camera", "authentic", "original", "bonafide", "bona-fide"}:
        return "negative"
    return "unknown"


def _balance_blocker_codes(by_split: dict[str, dict[str, int]]) -> list[str]:
    blockers: list[str] = []
    for split in ("train", "calibration", "test", "hidden-final"):
        counts = by_split.get(split)
        if counts is None:
            blockers.append(f"missing_{split.replace('-', '_')}_split")
            continue
        if counts["positive"] == 0:
            blockers.append(f"{split.replace('-', '_')}_missing_positive")
        if counts["negative"] == 0:
            blockers.append(f"{split.replace('-', '_')}_missing_negative")
    return blockers


def _count_value(value: object) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    return 0


def _text(value: object) -> str:
    if isinstance(value, str):
        return value.strip()
    return ""


def _bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "evaluation_only", "test_only"}
    return False
