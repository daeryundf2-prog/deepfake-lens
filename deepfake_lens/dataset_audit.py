from __future__ import annotations

import json
from pathlib import Path

from .dataset_discovery import discover_dataset
from .dataset_fingerprints import _duplicate_groups, _perceptual_duplicate_groups, _perceptual_split_leakage, _split_leakage
from .dataset_metadata import is_positive_label
from .dataset_split_policy import _split_role_policy
from .dataset_split_validation_groups import _split_validation_claim_ceiling, _split_validation_sample_counts
from .dataset_split_validation_records import _audit_validation_record
from .dataset_types import IMAGE_DATASET_EXTENSIONS, DatasetAudit
from .manifest_leakage import split_validation_balance_summary, split_validation_calibration_readiness

def audit_dataset(root: Path | str, *, recursive: bool = True) -> DatasetAudit:
    summary, records = discover_dataset(root, recursive=recursive)
    issues: list[str] = []
    if summary.total == 0:
        issues.append("dataset contains no supported files")
    if summary.positive == 0:
        issues.append("dataset has no positive ai/fake/synthetic labels")
    if summary.negative == 0:
        issues.append("dataset has no negative real/camera/authentic labels")
    if summary.unknown:
        issues.append(f"dataset has {summary.unknown} files with unknown labels")
    missing_splits = {"train", "val", "test"} - set(summary.splits)
    if missing_splits:
        issues.append("dataset is missing explicit splits: " + ", ".join(sorted(missing_splits)))

    positive_records = [record for record in records if is_positive_label(record.label)]
    masks = sum(1 for record in positive_records if record.mask_path)
    mask_coverage = {
        "positive_samples": len(positive_records),
        "with_mask": masks,
        "coverage": masks / max(1, len(positive_records)),
    }
    duplicate_groups = _duplicate_groups(records)
    if duplicate_groups:
        issues.append(f"dataset has {len(duplicate_groups)} duplicate content groups")
    split_leakage = _split_leakage(records)
    if split_leakage:
        issues.append(f"dataset has {len(split_leakage)} duplicate content groups crossing splits")
    perceptual_duplicate_groups = _perceptual_duplicate_groups(records)
    if perceptual_duplicate_groups:
        issues.append(f"dataset has {len(perceptual_duplicate_groups)} perceptual duplicate image groups")
    perceptual_split_leakage = _perceptual_split_leakage(records, perceptual_duplicate_groups)
    if perceptual_split_leakage:
        issues.append(f"dataset has {len(perceptual_split_leakage)} perceptual duplicate groups crossing splits")
    missing_license = sum(1 for record in records if not record.license)
    missing_dimensions = sum(1 for record in records if Path(record.path).suffix.lower() in IMAGE_DATASET_EXTENSIONS and not (record.width and record.height))
    positive_missing_source_label = sum(1 for record in positive_records if record.source_label in {"", "unknown-generator"})
    if missing_license:
        issues.append(f"dataset has {missing_license} records without local license metadata")
    if missing_dimensions:
        issues.append(f"dataset has {missing_dimensions} image records without dimensions")
    if positive_missing_source_label:
        issues.append(f"dataset has {positive_missing_source_label} positive records without source_label for attribution training")

    validation_records = [_audit_validation_record(record) for record in records]
    validation_sample_counts = _split_validation_sample_counts(validation_records)
    validation_balance = split_validation_balance_summary(validation_records)
    return DatasetAudit(
        summary=summary,
        issues=issues,
        mask_coverage=mask_coverage,
        duplicate_groups=duplicate_groups,
        split_leakage=split_leakage,
        perceptual_duplicate_groups=perceptual_duplicate_groups,
        perceptual_split_leakage=perceptual_split_leakage,
        split_coverage=dict(sorted(summary.splits.items())),
        source_coverage=dict(sorted(summary.sources.items())),
        metadata_coverage={
            "records": len(records),
            "with_license": len(records) - missing_license,
            "license_coverage": (len(records) - missing_license) / max(1, len(records)),
            "images_missing_dimensions": missing_dimensions,
            "with_source_label": sum(1 for record in records if record.source_label),
            "source_label_coverage": sum(1 for record in records if record.source_label and record.source_label != "unknown-generator") / max(1, len(records)),
            "positive_missing_source_label": positive_missing_source_label,
        },
        split_role_policy=_split_role_policy(),
        split_leakage_status="fail" if split_leakage or perceptual_split_leakage else "pass",
        balance_summary=validation_balance,
        calibration_readiness=split_validation_calibration_readiness(validation_sample_counts),
        claim_ceiling=_split_validation_claim_ceiling(validation_sample_counts, [], validation_balance),
    )


def write_audit(root: Path | str, output_path: Path | str, *, recursive: bool = True) -> DatasetAudit:
    audit = audit_dataset(root, recursive=recursive)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(audit.to_json(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return audit
