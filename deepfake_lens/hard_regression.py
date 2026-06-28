from __future__ import annotations

from typing import Final

from .hard_example_rows import dict_rows, media_type, strings

OPEN_HARD_REGRESSION_STATUSES: Final[set[str]] = {"missing_current", "still_failing"}


def partition_hard_regression_items(items: list[dict[str, object]]) -> dict[str, list[dict[str, object]]]:
    kept: list[dict[str, object]] = []
    exclusions: list[dict[str, object]] = []
    for item in items:
        if _is_retestable(item):
            kept.append(item)
        else:
            exclusions.append(_exclusion(item))
    return {"items": kept, "exclusions": exclusions}


def hard_regression_open_count(regression: dict[str, object]) -> int:
    if regression.get("status") != "evaluated":
        return 0
    return sum(1 for row in dict_rows(regression.get("items")) if row.get("current_status") in OPEN_HARD_REGRESSION_STATUSES)


def hard_regression_blockers(regression: dict[str, object], exclusions: list[dict[str, object]]) -> list[str]:
    blockers = ["hard_regression_not_improved"] if hard_regression_open_count(regression) else []
    blockers.extend(f"hard_regression_open:{item}" for item in hard_regression_open_classes(regression))
    return [*blockers, "hard_regression_exclusions_present"] if exclusions else blockers


def hard_regression_open_classes(regression: dict[str, object]) -> list[str]:
    if regression.get("status") != "evaluated":
        return []
    classes = {
        str(row.get("hard_class", "")).strip()
        for row in dict_rows(regression.get("items"))
        if row.get("current_status") in OPEN_HARD_REGRESSION_STATUSES and str(row.get("hard_class", "")).strip()
    }
    return sorted(classes)


def hard_regression_release_gate(
    split_leakage: dict[str, object],
    public_pack_status: dict[str, object],
    regression: dict[str, object],
    exclusions: list[dict[str, object]],
) -> dict[str, object]:
    blockers = [*strings(split_leakage.get("blockers")), *strings(public_pack_status.get("blockers")), *hard_regression_blockers(regression, exclusions)]
    return {
        "status": "blocked" if blockers else "clear",
        "blockers": sorted(set(blockers)),
        "claim_downgrade": "review_only_not_claim_basis" if blockers else "",
        "requirement": "Hard examples must stay outside train/calibration/held-out claim manifests and need redistribution permission for public packs.",
    }


def build_hard_regression_manifests(items: list[dict[str, object]]) -> list[dict[str, object]]:
    grouped: dict[tuple[str, str], list[dict[str, object]]] = {}
    for item in items:
        modality = _modality(item)
        reason = hard_regression_class(item)
        grouped.setdefault((modality, reason), []).append(item)
    return [
        {
            "manifest_type": "hard-examples-regression-only",
            "modality": modality,
            "reason": reason,
            "split_policy": "separate from train/calibration/held-out claim manifests",
            "items": rows,
        }
        for (modality, reason), rows in sorted(grouped.items())
    ]


def hard_regression_class(item: dict[str, object]) -> str:
    direct = str(item.get("hard_class", "")).strip()
    if direct:
        return direct
    return _reason(item, _modality(item))


def _modality(item: dict[str, object]) -> str:
    direct = str(item.get("media_type", "")).strip()
    return direct if direct else media_type(str(item.get("path", "")))


def _reason(item: dict[str, object], modality: str) -> str:
    failure_class = str(item.get("failure_class", "")).strip().lower()
    expected = str(item.get("expected", "")).lower()
    if failure_class in {"audio_replay_miss", "ood_abstention_miss", "provenance_conflict", "source_false_attribution", "video_scene_miss"}:
        return failure_class
    if "scene" in failure_class and modality == "video":
        return "video_scene_miss"
    if "replay" in failure_class and modality == "audio":
        return "audio_replay_miss"
    if "ood" in failure_class or "open_set" in failure_class or expected == "unknown_open_set":
        return "ood_abstention_miss"
    if "provenance" in failure_class:
        return "provenance_conflict"
    failure_mode = str(item.get("failure_mode", ""))
    match failure_mode:
        case "false_positive":
            return f"{modality}_false_positive"
        case "false_negative":
            if modality == "video":
                return "video_clip_miss"
            if modality == "audio" or expected in {"spoof", "spoofed"}:
                return "audio_spoof_miss"
            return f"{modality}_false_negative"
        case "source_confusion":
            return "source_false_attribution"
        case "low_confidence_or_unknown":
            return "provenance_conflict" if modality == "unknown" else f"{modality}_low_confidence_or_unknown"
        case _:
            return failure_mode or "unknown_failure"


def _is_retestable(item: dict[str, object]) -> bool:
    return bool(str(item.get("path", "")).strip() and str(item.get("file_sha256", "")).strip())


def _exclusion(item: dict[str, object]) -> dict[str, object]:
    modality = _modality(item)
    return {
        "reason": "missing_path_or_fingerprint",
        "failure_mode": str(item.get("failure_mode", "")),
        "modality": modality,
        "path": str(item.get("path", "")),
        "file_sha256": str(item.get("file_sha256", "")),
        "label_source": str(item.get("label_source", "")),
        "source": str(item.get("source", "")),
        "generator": str(item.get("generator", "")),
        "split_assignment": "hard-regression-excluded",
        "claim_downgrade": "review_only_not_claim_basis",
    }
