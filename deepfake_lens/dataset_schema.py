from __future__ import annotations

import json
from pathlib import Path

from .dataset_types import (ASSET_COMMERCIAL_USE_STATUSES, ASSET_INSTALL_MODES, ASSET_INVENTORY_REQUIRED_FIELDS, ASSET_INVENTORY_SCHEMA_VERSION, ASSET_REDISTRIBUTION_STATUSES, GROUND_TRUTH_SCHEMA_VERSION, NEGATIVE_LABELS, POSITIVE_LABELS, SPLIT_NAMES)
from .dataset_values import _looks_like_sha256, _optional_str

def ground_truth_schema() -> dict[str, object]:
    return {
        "version": GROUND_TRUTH_SCHEMA_VERSION,
        "required_fields": ["path", "label", "split", "source"],
        "recommended_fields": [
            "generator",
            "source_label",
            "source_family",
            "source_confidence",
            "license",
            "mask_path",
            "width",
            "height",
            "size_bytes",
            "fingerprint",
            "notes",
        ],
        "labels": {"positive": sorted(POSITIVE_LABELS), "negative": sorted(NEGATIVE_LABELS), "canonical": ["ai", "edited", "real", "unknown"]},
        "splits": sorted(SPLIT_NAMES | {"unspecified"}),
        "mask_sidecars": ["<stem>.mask.png", "<filename>.<ext>.mask.png", "<stem>_mask.png"],
        "rules": [
            "Prefer official CSV/JSON labels over folder-name inference when importing public datasets.",
            "Do not place identical fingerprints in multiple splits.",
            "Use generator for concrete model/tool names such as sdxl, flux, imagen, midjourney, camera, or scanner.",
            "Use source_label for closed-set source attribution targets such as flux-bfl, midjourney-niji, openai-gpt-image-dalle-sora, or real-camera.",
            "Use source_confidence to separate explicit metadata/sidecar labels from weak folder-name inference.",
            "Record license or source terms before using a dataset for model training or benchmark claims.",
            "Keep path values local; do not require outbound network calls during scan/eval/train.",
        ],
    }


def asset_inventory_schema() -> dict[str, object]:
    return {
        "version": ASSET_INVENTORY_SCHEMA_VERSION,
        "required_fields": list(ASSET_INVENTORY_REQUIRED_FIELDS),
        "install_modes": list(ASSET_INSTALL_MODES),
        "redistribution_statuses": list(ASSET_REDISTRIBUTION_STATUSES),
        "commercial_use_statuses": list(ASSET_COMMERCIAL_USE_STATUSES),
        "rules": [
            "Use bundled only for assets shipped inside the package and permitted for redistribution.",
            "Use user-provided for local checkpoints or datasets supplied by the operator.",
            "Use manual-gated for access-controlled, requested, or terms-gated assets.",
            "Use dry-run-only for planning/watchlist records that cannot be executed yet.",
            "Use unsupported when the asset is intentionally documented as unavailable to Deepfake Lens.",
            "Enabled release profiles require url, license, and checksum_sha256 before release readiness can pass.",
        ],
    }


def validate_asset_inventory(records: list[dict[str, object]]) -> dict[str, object]:
    blockers: list[str] = []
    warnings: list[str] = []
    for index, record in enumerate(records, start=1):
        blockers.extend(_asset_inventory_record_blockers(index, record))
        warnings.extend(_asset_inventory_record_warnings(index, record))
    return {
        "version": "deepfake-lens-asset-inventory-validation-v1",
        "schema_version": ASSET_INVENTORY_SCHEMA_VERSION,
        "valid": not blockers,
        "record_count": len(records),
        "blockers": blockers,
        "warnings": warnings,
    }


def write_ground_truth_schema(path: Path | str) -> dict[str, object]:
    payload = ground_truth_schema()
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _asset_inventory_record_blockers(index: int, record: dict[str, object]) -> list[str]:
    blockers: list[str] = []
    for field in ASSET_INVENTORY_REQUIRED_FIELDS:
        if not _optional_str(record.get(field)):
            blockers.append(f"record {index} missing required field: {field}")
    install_mode = _optional_str(record.get("install_mode"))
    if install_mode and install_mode not in ASSET_INSTALL_MODES:
        blockers.append(f"record {index} has unsupported install_mode: {install_mode}")
    redistribution = _optional_str(record.get("redistribution"))
    if redistribution and redistribution not in ASSET_REDISTRIBUTION_STATUSES:
        blockers.append(f"record {index} has unsupported redistribution: {redistribution}")
    commercial_use = _optional_str(record.get("commercial_use"))
    if commercial_use and commercial_use not in ASSET_COMMERCIAL_USE_STATUSES:
        blockers.append(f"record {index} has unsupported commercial_use: {commercial_use}")
    checksum = _optional_str(record.get("checksum_sha256"))
    if checksum and not _looks_like_sha256(checksum):
        blockers.append(f"record {index} has invalid checksum_sha256")
    return blockers


def _asset_inventory_record_warnings(index: int, record: dict[str, object]) -> list[str]:
    warnings: list[str] = []
    install_mode = _optional_str(record.get("install_mode"))
    redistribution = _optional_str(record.get("redistribution"))
    commercial_use = _optional_str(record.get("commercial_use"))
    if install_mode in {"manual-gated", "dry-run-only", "unsupported"}:
        warnings.append(f"record {index} is not automatically installable: {install_mode}")
    if redistribution in {"not_allowed", "evaluation_only", "unknown", "needs_review"}:
        warnings.append(f"record {index} redistribution is restricted: {redistribution}")
    if commercial_use in {"not_allowed", "unknown", "needs_review"}:
        warnings.append(f"record {index} commercial use is restricted: {commercial_use}")
    return warnings
