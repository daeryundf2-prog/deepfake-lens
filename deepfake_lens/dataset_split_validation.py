from __future__ import annotations

import json
from pathlib import Path

from .dataset_manifest_public import _manifest_root, _read_manifest_rows
from .dataset_split_policy import _split_role_policy
from .dataset_split_validation_groups import (_split_validation_claim_ceiling, _split_validation_duplicate_groups, _split_validation_leakage_blockers, _split_validation_license_status, _split_validation_perceptual_duplicate_groups, _split_validation_perceptual_leakage_blockers, _split_validation_sample_counts, _split_validation_source_datasets)
from .dataset_split_validation_records import (_split_validation_label_blockers, _split_validation_metadata_blockers, _split_validation_record, _split_validation_role_blockers)
from .dataset_types import CLAIM_SAMPLE_THRESHOLDS
from .manifest_leakage import build_manifest_leakage_report, split_validation_balance_summary, split_validation_calibration_readiness

def validate_split_manifest(manifest_path: Path | str, *, root: Path | str | None = None) -> dict[str, object]:
    path = Path(manifest_path)
    manifest_root = Path(root) if root is not None else _manifest_root(path) or path.parent
    rows = _read_manifest_rows(path)
    records = [_split_validation_record(row, manifest_root) for row in rows]
    blockers: list[dict[str, object]] = []
    split_leakage = _split_validation_leakage_blockers(records)
    perceptual_duplicate_groups = _split_validation_perceptual_duplicate_groups(records)
    perceptual_split_leakage = _split_validation_perceptual_leakage_blockers(records, perceptual_duplicate_groups)
    leakage_report, leakage_blockers = build_manifest_leakage_report(records, exact_blockers=split_leakage, perceptual_blockers=perceptual_split_leakage)
    blockers.extend(split_leakage)
    blockers.extend(perceptual_split_leakage)
    blockers.extend(leakage_blockers)
    blockers.extend(_split_validation_role_blockers(records))
    blockers.extend(_split_validation_label_blockers(records))
    blockers.extend(_split_validation_metadata_blockers(records, manifest_root))
    blocker_codes = sorted({str(blocker["code"]) for blocker in blockers})
    split_counts: dict[str, int] = {}
    for record in records:
        split = str(record["split"])
        split_counts[split] = split_counts.get(split, 0) + 1
    sample_counts = _split_validation_sample_counts(records)
    balance_summary = split_validation_balance_summary(records)
    calibration_readiness = split_validation_calibration_readiness(sample_counts)
    license_status = _split_validation_license_status(records)
    claim_ceiling = _split_validation_claim_ceiling(sample_counts, blockers, balance_summary)
    return {
        "version": "deepfake-lens-split-manifest-validation-v1",
        "manifest_path": str(path),
        "root": str(manifest_root),
        "valid": not blockers,
        "status": "pass" if not blockers else "fail",
        "record_count": len(records),
        "blocker_codes": blocker_codes,
        "blockers": blockers,
        "split_counts": dict(sorted(split_counts.items())),
        "sample_counts": sample_counts,
        "balance_summary": balance_summary,
        "calibration_readiness": calibration_readiness,
        "license_status": license_status,
        "citation_urls": sorted({str(record["citation_url"]) for record in records if record["citation_url"]}),
        "source_datasets": _split_validation_source_datasets(records),
        "duplicate_groups": _split_validation_duplicate_groups(records),
        "split_leakage": split_leakage,
        "split_leakage_status": "fail" if split_leakage or perceptual_split_leakage or leakage_blockers else "pass",
        "leakage_report": leakage_report,
        "perceptual_duplicate_groups": perceptual_duplicate_groups,
        "perceptual_split_leakage": perceptual_split_leakage,
        "claim_ceiling": claim_ceiling,
        "claim_thresholds": CLAIM_SAMPLE_THRESHOLDS,
        "split_policy": _split_role_policy(),
    }


def write_split_manifest_validation(manifest_path: Path | str, output_path: Path | str, *, root: Path | str | None = None) -> dict[str, object]:
    payload = validate_split_manifest(manifest_path, root=root)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload
