from __future__ import annotations

from .dataset_types import CLAIM_SAMPLE_THRESHOLDS
from .dataset_values import _all_media_meet_threshold, _count_value, _label_bucket

def _split_validation_leakage_blockers(records: list[dict[str, object]]) -> list[dict[str, object]]:
    by_fingerprint: dict[str, list[dict[str, object]]] = {}
    for record in records:
        fingerprint = str(record["fingerprint"])
        if fingerprint:
            by_fingerprint.setdefault(fingerprint, []).append(record)
    blockers = []
    for fingerprint, members in sorted(by_fingerprint.items()):
        splits = sorted({str(member["split"]) for member in members})
        if len(splits) > 1:
            blockers.append(
                {
                    "code": "split_leakage",
                    "fingerprint": fingerprint,
                    "splits": splits,
                    "paths": [str(member["path"]) for member in members],
                }
            )
            if "hidden-final" in splits:
                blockers.append(
                    {
                        "code": "hidden_final_leakage",
                        "fingerprint": fingerprint,
                        "splits": splits,
                        "paths": [str(member["path"]) for member in members],
                    }
                )
    return blockers


def _split_validation_duplicate_groups(records: list[dict[str, object]]) -> list[dict[str, object]]:
    by_fingerprint: dict[str, list[dict[str, object]]] = {}
    for record in records:
        fingerprint = str(record["fingerprint"])
        if fingerprint:
            by_fingerprint.setdefault(fingerprint, []).append(record)
    return [
        {
            "fingerprint": fingerprint,
            "paths": [str(member["path"]) for member in members],
            "splits": sorted({str(member["split"]) for member in members}),
        }
        for fingerprint, members in sorted(by_fingerprint.items())
        if len(members) > 1
    ]


def _split_validation_perceptual_duplicate_groups(records: list[dict[str, object]]) -> list[dict[str, object]]:
    by_hash: dict[str, list[dict[str, object]]] = {}
    for record in records:
        perceptual_hash = str(record["perceptual_hash"])
        if perceptual_hash:
            by_hash.setdefault(perceptual_hash, []).append(record)
    return [
        {
            "perceptual_hash": perceptual_hash,
            "paths": [str(member["path"]) for member in members],
            "splits": sorted({str(member["split"]) for member in members}),
        }
        for perceptual_hash, members in sorted(by_hash.items())
        if len(members) > 1
    ]


def _split_validation_perceptual_leakage_blockers(records: list[dict[str, object]], groups: list[dict[str, object]]) -> list[dict[str, object]]:
    by_path = {str(record["path"]): record for record in records}
    blockers: list[dict[str, object]] = []
    for group in groups:
        raw_paths = group.get("paths")
        paths = [str(path) for path in raw_paths] if isinstance(raw_paths, list) else []
        splits = sorted({str(by_path[path]["split"]) for path in paths if path in by_path})
        if len(splits) > 1:
            blockers.append({"code": "perceptual_split_leakage", "perceptual_hash": group.get("perceptual_hash", ""), "splits": splits, "paths": paths})
    return blockers


def _split_validation_sample_counts(records: list[dict[str, object]]) -> dict[str, object]:
    by_media_type: dict[str, dict[str, object]] = {}
    for record in records:
        media_type = str(record["media_type"] or "unspecified")
        split = str(record["split"])
        label = str(record["label"])
        media_counts = by_media_type.setdefault(media_type, {"total": 0, "positive": 0, "negative": 0, "unknown": 0})
        media_counts["total"] = _count_value(media_counts.get("total")) + 1
        split_counts = media_counts.setdefault(split, {"total": 0, "positive": 0, "negative": 0, "unknown": 0})
        if isinstance(split_counts, dict):
            split_counts["total"] = _count_value(split_counts.get("total")) + 1
            bucket = _label_bucket(label)
            media_counts[bucket] = _count_value(media_counts.get(bucket)) + 1
            split_counts[bucket] = _count_value(split_counts.get(bucket)) + 1
    return {"by_media_type": dict(sorted(by_media_type.items()))}


def _split_validation_license_status(records: list[dict[str, object]]) -> dict[str, object]:
    with_license = sum(1 for record in records if record["license"])
    with_citation_url = sum(1 for record in records if record["citation_url"])
    total = len(records)
    return {
        "status": "pass" if total > 0 and with_license == total and with_citation_url == total else "fail",
        "records": total,
        "with_license": with_license,
        "with_citation_url": with_citation_url,
        "license_coverage": with_license / max(1, total),
        "citation_url_coverage": with_citation_url / max(1, total),
    }


def _split_validation_source_datasets(records: list[dict[str, object]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for record in records:
        source_dataset = str(record["source_dataset"] or "unspecified")
        counts[source_dataset] = counts.get(source_dataset, 0) + 1
    return dict(sorted(counts.items()))


def _split_validation_claim_ceiling(sample_counts: dict[str, object], blockers: list[dict[str, object]], balance_summary: dict[str, object]) -> str:
    if blockers:
        return "not-claimable"
    if balance_summary.get("status") != "pass":
        return "sample-only"
    by_media_type = sample_counts.get("by_media_type")
    if not isinstance(by_media_type, dict) or not by_media_type:
        return "sample-only"
    if _all_media_meet_threshold(by_media_type, CLAIM_SAMPLE_THRESHOLDS["L4"]):
        return "L4"
    if _all_media_meet_threshold(by_media_type, CLAIM_SAMPLE_THRESHOLDS["L3"]):
        return "L3"
    return "sample-only"
