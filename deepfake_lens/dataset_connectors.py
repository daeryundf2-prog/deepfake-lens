from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from deepfake_lens.dataset_connector_catalog import (
    EVALUATION_ONLY_KEYS,
    HIDDEN_FINAL_KEYS,
    MANUAL_ACCESS_MARKERS,
    NO_TRAINING_KEYS,
    REQUIRED_CONNECTOR_KEYS,
    SUPPLEMENTAL_ROWS,
)
from deepfake_lens.dataset_connector_fixtures import (
    build_dataset_connector_smoke_fixtures,
    write_dataset_connector_smoke_fixtures,
)
from deepfake_lens.dataset_sources import list_dataset_sources


__all__ = [
    "build_dataset_connector_dry_run",
    "build_dataset_connector_smoke_fixtures",
    "build_dataset_connector_status",
    "write_dataset_connector_smoke_fixtures",
]


def build_dataset_connector_status(*, data_root: Path | str = Path("data/raw")) -> dict[str, object]:
    data_root_path = Path(data_root)
    rows = [
        _connector_status_row(key, _catalog().get(key), data_root_path / key)
        for key in REQUIRED_CONNECTOR_KEYS
    ]
    return {
        "version": "deepfake-lens-dataset-connector-status-v1",
        "generated_at": _utc_now(),
        "data_root": str(data_root_path),
        "required_connector_count": len(REQUIRED_CONNECTOR_KEYS),
        "connectors": rows,
        "summary": {
            "availability_status_counts": _count(rows, "availability_status", ("available-locally", "manual-gated", "unsupported")),
            "usage_status_counts": _count(rows, "usage_status", ("training-after-gates", "evaluation-only", "commercial-use-blocked", "commercial-use-unknown")),
            "available_locally": [row["key"] for row in rows if row["availability_status"] == "available-locally"],
            "missing_but_nonfatal": [row["key"] for row in rows if row["availability_status"] != "available-locally"],
        },
        "guardrails": [
            "No connector starts network writes during status audit.",
            "Manual-gated datasets require operator terms acceptance, checksum capture, and local manifest import.",
            "Evaluation-only or hidden-final splits cannot be used for training or threshold calibration.",
            "Missing connectors reduce evidence strength but do not break ordinary local scans.",
        ],
    }


def build_dataset_connector_dry_run(source_key: str, *, out_root: Path | str, rows: int = 100) -> dict[str, object]:
    catalog_row = _catalog().get(source_key)
    status = _connector_status_row(source_key, catalog_row, Path(out_root))
    return {
        "version": "deepfake-lens-dataset-connector-dry-run-v1",
        "source_key": source_key,
        "source_name": status["name"],
        "dry_run": True,
        "network_writes": "disabled",
        "downloads_started": 0,
        "rows_requested": rows,
        "out_root": str(out_root),
        "availability_status": status["availability_status"],
        "usage_status": status["usage_status"],
        "split_role": status["split_role"],
        "training_allowed": status["training_allowed"],
        "calibration_allowed": status["calibration_allowed"],
        "manual_gates": [
            "operator_terms_required",
            "license_review_required",
            "checksum_manifest_required",
            "local_manifest_import_required",
            "split_leakage_check_required",
        ],
        "next_safe_command": (
            "python -m deepfake_lens dataset "
            f"{Path(out_root)} --manifest-out artifacts/datasets/{source_key}/manifest.json "
            "--fingerprints --checksum-out artifacts/datasets/"
            f"{source_key}/checksums.sha256 --audit-out artifacts/datasets/{source_key}/audit.json"
        ),
    }


def write_dataset_connector_status(path: Path | str, *, data_root: Path | str = Path("data/raw")) -> dict[str, object]:
    payload = build_dataset_connector_status(data_root=data_root)
    _write_json(Path(path), payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit public deepfake dataset connector status without downloading media.")
    parser.add_argument("--data-root", type=Path, default=Path("data/raw"))
    parser.add_argument("--status-out", type=Path)
    parser.add_argument("--smoke-out", type=Path)
    args = parser.parse_args(argv)
    status = build_dataset_connector_status(data_root=args.data_root)
    if args.status_out:
        _write_json(args.status_out, status)
    if args.smoke_out:
        write_dataset_connector_smoke_fixtures(args.smoke_out)
    if not args.status_out:
        print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0


def _catalog() -> dict[str, dict[str, object]]:
    payload = list_dataset_sources()
    source_rows = payload.get("sources", [])
    if not isinstance(source_rows, list):
        source_rows = []
    rows = {
        str(row["key"]): dict(row)
        for row in source_rows
        if isinstance(row, dict) and isinstance(row.get("key"), str)
    }
    rows.update(SUPPLEMENTAL_ROWS)
    return rows


def _connector_status_row(source_key: str, source: dict[str, object] | None, local_root: Path) -> dict[str, object]:
    if source is None:
        return _unsupported_row(source_key, local_root)
    available = _has_local_files(local_root)
    redistribution = _redistribution(source)
    commercial_use = _commercial_use(source)
    split_role = "hidden-final" if source_key in HIDDEN_FINAL_KEYS else "held-out"
    usage_status = _usage_status(source_key, commercial_use)
    training_allowed = (
        source_key not in NO_TRAINING_KEYS
        and split_role != "hidden-final"
        and usage_status == "training-after-gates"
    )
    calibration_allowed = training_allowed and split_role != "hidden-final"
    return {
        "key": source_key,
        "name": str(source.get("name", source_key)),
        "modalities": _string_list(source.get("modalities")),
        "access": str(source.get("access", "unknown")),
        "url": str(source.get("url", "")),
        "license_note": str(source.get("license_note", "")),
        "availability_status": "available-locally" if available else _availability_status(source),
        "usage_status": usage_status,
        "evidence_strength_effect": "full-local-evidence-possible" if available else "missing-source-reduces-strength",
        "local_path": str(local_root),
        "asset_inventory": _asset_inventory(source, local_root),
        "redistribution": redistribution,
        "commercial_use": commercial_use,
        "split_role": split_role,
        "allowed_split_roles": [split_role],
        "training_allowed": training_allowed,
        "calibration_allowed": calibration_allowed,
        "hidden_final_rejected_for_training": split_role == "hidden-final" and not training_allowed,
        "dry_run_only": True,
        "network_writes": "disabled",
    }


def _unsupported_row(source_key: str, local_root: Path) -> dict[str, object]:
    return {
        "key": source_key,
        "name": source_key,
        "modalities": [],
        "access": "unsupported",
        "url": "",
        "license_note": "",
        "availability_status": "unsupported",
        "usage_status": "commercial-use-unknown",
        "evidence_strength_effect": "unsupported-source-excluded",
        "local_path": str(local_root),
        "asset_inventory": [],
        "redistribution": "unknown",
        "commercial_use": "unknown",
        "split_role": "unsupported",
        "allowed_split_roles": [],
        "training_allowed": False,
        "calibration_allowed": False,
        "hidden_final_rejected_for_training": False,
        "dry_run_only": True,
        "network_writes": "disabled",
    }


def _asset_inventory(source: dict[str, object], local_root: Path) -> list[dict[str, object]]:
    inventory = source.get("asset_inventory")
    if isinstance(inventory, list) and inventory and isinstance(inventory[0], dict):
        record = dict(inventory[0])
        record["local_path"] = str(local_root)
        return [record]
    return [
        {
            "asset_type": "dataset",
            "name": str(source.get("name", "")),
            "url": str(source.get("url", "")),
            "license": str(source.get("license_note", "")),
            "checksum_sha256": "",
            "version_or_date": "2026-06-04",
            "citation": str(source.get("url", "")),
            "local_path": str(local_root),
            "redistribution": _redistribution(source),
            "install_mode": "manual-gated",
            "commercial_use": _commercial_use(source),
            "source_key": str(source.get("key", "")),
        }
    ]


def _availability_status(source: dict[str, object]) -> str:
    access = str(source.get("access", "")).lower()
    if any(marker in access for marker in MANUAL_ACCESS_MARKERS):
        return "manual-gated"
    return "manual-gated"


def _usage_status(source_key: str, commercial_use: str) -> str:
    if source_key in EVALUATION_ONLY_KEYS:
        return "evaluation-only"
    if commercial_use == "not_allowed":
        return "commercial-use-blocked"
    if commercial_use in {"unknown", "needs_review"}:
        return "commercial-use-unknown"
    return "training-after-gates"


def _redistribution(source: dict[str, object]) -> str:
    inventory = _first_inventory(source)
    if inventory:
        return str(inventory.get("redistribution", "unknown"))
    note = str(source.get("license_note", "")).lower()
    if "do not redistribute" in note or "cannot be used" in note or "non-commercial" in note:
        return "not_allowed"
    if "review" in note or "verify" in note or "confirm" in note or "check" in note:
        return "needs_review"
    return "unknown"


def _commercial_use(source: dict[str, object]) -> str:
    inventory = _first_inventory(source)
    if inventory:
        return str(inventory.get("commercial_use", "unknown"))
    note = str(source.get("license_note", "")).lower()
    if "non-commercial" in note or "commercial use is prohibited" in note or "cannot be used" in note:
        return "not_allowed"
    if "review" in note or "verify" in note or "confirm" in note or "check" in note:
        return "needs_review"
    return "unknown"


def _first_inventory(source: dict[str, object]) -> dict[str, object] | None:
    inventory = source.get("asset_inventory")
    if isinstance(inventory, list) and inventory and isinstance(inventory[0], dict):
        return inventory[0]
    return None


def _has_local_files(path: Path) -> bool:
    return path.is_dir() and any(child.is_file() for child in path.rglob("*"))


def _string_list(value: object) -> list[str]:
    if isinstance(value, list | tuple):
        return [str(item) for item in value]
    return []


def _count(rows: list[dict[str, object]], field: str, expected: tuple[str, ...]) -> dict[str, int]:
    counts = {key: 0 for key in expected}
    for row in rows:
        value = str(row.get(field, ""))
        counts[value] = counts.get(value, 0) + 1
    return counts


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


if __name__ == "__main__":
    raise SystemExit(main())
