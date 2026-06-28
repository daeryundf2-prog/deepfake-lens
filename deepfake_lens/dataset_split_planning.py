from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from .dataset_discovery import discover_dataset
from .dataset_fingerprints import _stable_unit_interval, file_fingerprint
from .dataset_split_policy import _split_role_permissions, _split_role_policy
from .dataset_types import DatasetRecord
from .dataset_values import _label_bucket

def plan_dataset_splits(
    root: Path | str,
    *,
    recursive: bool = True,
    train_ratio: float = 0.8,
    val_ratio: float = 0.1,
    test_ratio: float = 0.1,
    hidden_final_ratio: float = 0.0,
    seed: str = "deepfake-lens-v1",
) -> dict[str, object]:
    summary, records = discover_dataset(root, recursive=recursive)
    ratios = {
        "train": train_ratio,
        "calibration": val_ratio,
        "test": test_ratio,
        "hidden-final": hidden_final_ratio,
    }
    role_ratios = {role: ratio for role, ratio in ratios.items() if ratio > 0}
    total_ratio = sum(role_ratios.values())
    if total_ratio <= 0:
        raise ValueError("split ratios must add up to a positive number")
    role_targets = _split_role_targets(len(records), role_ratios)
    role_sequence = _balanced_role_sequence(role_targets)
    planned = []
    counts: dict[str, int] = {role: 0 for role in role_ratios}
    remaining = dict(role_targets)
    grouped_records = _records_by_balance_bucket(records, seed)
    for bucket_index, members in enumerate(grouped_records.values()):
        for member_index, record in enumerate(members):
            split = _next_available_role(role_sequence, remaining, member_index + bucket_index)
            counts[split] += 1
            remaining[split] -= 1
            planned.append({**asdict(record), **_split_role_permissions(split), "planned_split": split, "fingerprint": file_fingerprint(record.path)})
    planned.sort(key=lambda row: str(row["path"]))
    return {
        "version": "deepfake-lens-balanced-split-plan-v1",
        "root": str(Path(root)),
        "roles": list(role_ratios),
        "ratios": role_ratios,
        "seed": seed,
        "summary": summary.to_json(),
        "counts": counts,
        "balance": _planned_split_balance(planned),
        "split_role_policy": _split_role_policy(),
        "split_leakage_status": "not_checked_without_manifest_validation",
        "records": planned,
    }


def write_split_plan(root: Path | str, output_path: Path | str, **kwargs) -> dict[str, object]:
    plan = plan_dataset_splits(root, **kwargs)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return plan


def _split_role_targets(record_count: int, ratios: dict[str, float]) -> dict[str, int]:
    raw_targets = {role: record_count * ratio / sum(ratios.values()) for role, ratio in ratios.items()}
    targets = {role: int(value) for role, value in raw_targets.items()}
    missing = record_count - sum(targets.values())
    remainders = sorted(raw_targets, key=lambda role: (raw_targets[role] - targets[role], role), reverse=True)
    for role in remainders[:missing]:
        targets[role] += 1
    return targets


def _balanced_role_sequence(targets: dict[str, int]) -> list[str]:
    positions: list[tuple[float, str]] = []
    for role, count in targets.items():
        for index in range(count):
            positions.append(((index + 0.5) / count if count else 1.0, role))
    return [role for _, role in sorted(positions)]


def _next_available_role(sequence: list[str], remaining: dict[str, int], offset: int) -> str:
    for step in range(len(sequence)):
        role = sequence[(offset + step) % len(sequence)]
        if remaining[role] > 0:
            return role
    raise ValueError("no split role capacity remains")


def _records_by_balance_bucket(records: list[DatasetRecord], seed: str) -> dict[str, list[DatasetRecord]]:
    groups: dict[str, list[DatasetRecord]] = {}
    for record in records:
        bucket = "|".join([record.media_type or "unspecified", _label_bucket(record.label)])
        groups.setdefault(bucket, []).append(record)
    return {
        bucket: sorted(members, key=lambda record: _stable_unit_interval(seed, record.path))
        for bucket, members in sorted(groups.items())
    }


def _planned_split_balance(rows: list[dict[str, object]]) -> dict[str, object]:
    by_role: dict[str, dict[str, int]] = {}
    for row in rows:
        role = str(row["planned_split"])
        label = str(row["label"])
        counts = by_role.setdefault(role, {"total": 0, "positive": 0, "negative": 0, "unknown": 0})
        counts["total"] += 1
        counts[_label_bucket(label)] += 1
    return {"by_role": dict(sorted(by_role.items()))}
