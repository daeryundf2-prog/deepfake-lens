from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .json_types import object_rows
from .public_benchmark_farm_caps import build_workflow_state_records, cap_rows, failure_records, repair_records, resource_caps


SCHEMA_VERSION = "deepfake-lens-public-benchmark-farm-v2"
EXTENSION_MODALITIES = {
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
    ".webp": "image",
    ".mp4": "video",
    ".mov": "video",
    ".mkv": "video",
    ".wav": "audio",
    ".flac": "audio",
    ".mp3": "audio",
    ".json": "provenance",
    ".jsonl": "provenance",
    ".txt": "source_attribution",
    ".md": "source_attribution",
}


@dataclass(frozen=True, slots=True)
class LocalFileAttempt:
    path: Path
    modality: str


def build_public_benchmark_farm(
    evidence_root: Path | str,
    *,
    local_data_root: Path | str | None = None,
    max_attempts: int = 100,
) -> dict[str, object]:
    evidence = Path(evidence_root)
    search_roots = _search_roots(evidence, Path(local_data_root) if local_data_root is not None else None)
    attempts = _local_attempts(search_roots, max_attempts=max_attempts)
    datasets = [_dataset_row(row, evidence) for row in cap_rows()]
    failures = failure_records(datasets)
    validation_matrix = [_validation_row(index, attempt) for index, attempt in enumerate(attempts, start=1)]
    limitations = _limitations(max_attempts, validation_matrix, search_roots)
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_artifacts": _source_artifacts(evidence),
        "existing_surfaces_reused": [
            "dataset-fetch",
            "dataset-import",
            "dataset-validate",
            "benchmark",
            "public-smoke-report",
            "failure-loop",
            "readiness",
        ],
        "command_matrix": _command_matrix(datasets),
        "per_dataset_matrix": _per_dataset_matrix(datasets),
        "workflow_state_records": build_workflow_state_records(datasets),
        "datasets": datasets,
        "modality_summaries": _modality_summaries(datasets, validation_matrix),
        "validation_matrix": validation_matrix,
        "failure_records": failures,
        "repair_records": repair_records(datasets),
        "resource_caps": resource_caps(max_attempts, search_roots),
        "detector_uplift_claimed": False,
        "claim_boundary": "accounting-only; validation attempts and dataset caps do not change detector-performance metrics",
        "overall_readiness_policy": {
            "required_modality_failure_policy": "block_overall_readiness",
            "average_away_required_modality_failures": False,
            "required_modalities": ["image", "video", "audio", "provenance", "source_attribution"],
            "blocking_caps": ["gated_access", "unavailable"],
        },
        "claim_caps": [{"dataset": row["dataset"], "modality": row["modality"], "expected_cap": row["expected_cap"]} for row in datasets],
        "limitations": limitations,
    }


def write_public_benchmark_farm(
    out: Path | str,
    failures_md_out: Path | str,
    *,
    evidence_root: Path | str,
    local_data_root: Path | str | None = None,
    max_attempts: int = 100,
) -> dict[str, object]:
    payload = build_public_benchmark_farm(evidence_root, local_data_root=local_data_root, max_attempts=max_attempts)
    _write_json(Path(out), payload)
    _write_failures_markdown(Path(failures_md_out), payload)
    return payload


def _dataset_row(cap: dict[str, str], evidence: Path) -> dict[str, object]:
    key = cap["key"]
    local_root = evidence / "public-benchmark-farm-data" / key
    fetch_source = cap["fetch_source"]
    fetch_command = (
        f"uv run python -m deepfake_lens.cli dataset-fetch --source {fetch_source} --rows 100 --out-root {local_root}"
        if fetch_source
        else f"uv run python -m deepfake_lens.dataset_connectors --data-root {local_root.parent} --status-out {local_root / 'connector-status.json'}"
    )
    return {
        "dataset": key,
        "modality": cap["modality"],
        "expected_cap": cap["cap"],
        "citation_url": cap["url"],
        "cap_reason": cap["reason"],
        "download_command": fetch_command,
        "import_command": f"uv run python -m deepfake_lens.cli dataset-import {local_root / (key + '_rows.csv')} --root {local_root} --out {local_root / 'manifest.json'}",
        "validate_command": f"uv run python -m deepfake_lens.cli dataset-validate {local_root / 'manifest.json'} --root {local_root} --out {local_root / 'validation.json'}",
        "benchmark_command": f"uv run python -m deepfake_lens.cli benchmark {local_root} --manifest {local_root / 'manifest.json'} --pixel-modes off --json-out {local_root / 'benchmark.json'}",
        "report_command": f"uv run python -m deepfake_lens.cli public-benchmark-farm --evidence-root {evidence} --out {evidence / 'public-benchmark-farm.json'} --failures-md-out {evidence / 'public-failures-and-fixes.md'}",
    }


def _command_matrix(datasets: list[dict[str, object]]) -> list[dict[str, object]]:
    return [
        {"dataset": str(row["dataset"]), "sequence": ["download", "import", "validate", "benchmark", "report"], "commands": {key: row[f"{key}_command"] for key in ("download", "import", "validate", "benchmark", "report")}}
        for row in datasets
    ]


def _per_dataset_matrix(datasets: list[dict[str, object]]) -> list[dict[str, object]]:
    failures = {str(row["dataset"]): row for row in failure_records(datasets)}
    repairs = {str(row["dataset"]): row for row in repair_records(datasets)}
    return [
        {
            "dataset": str(row["dataset"]),
            "modality": str(row["modality"]),
            "expected_cap": str(row["expected_cap"]),
            "download_import_validate_benchmark_report": [str(row[f"{step}_command"]) for step in ("download", "import", "validate", "benchmark", "report")],
            "failure_record": failures.get(str(row["dataset"]), {}),
            "repair_record": repairs.get(str(row["dataset"]), {}),
        }
        for row in datasets
    ]


def _validation_row(index: int, attempt: LocalFileAttempt) -> dict[str, object]:
    stat = attempt.path.stat()
    return {
        "attempt": index,
        "file_id": attempt.path.name,
        "path": str(attempt.path),
        "modality": attempt.modality,
        "status": "attempted",
        "size_bytes": stat.st_size,
    }


def _modality_summaries(datasets: list[dict[str, object]], validation_rows: list[dict[str, object]]) -> dict[str, object]:
    modalities = ["image", "video", "audio", "provenance", "source_attribution"]
    return {
        modality: {
            "datasets": len([row for row in datasets if row["modality"] == modality]),
            "validation_attempts": len([row for row in validation_rows if row["modality"] == modality]),
            "required_failure_blocks_overall": any(row["expected_cap"] in {"gated_access", "unavailable"} for row in datasets if row["modality"] == modality),
        }
        for modality in modalities
    }


def _local_attempts(search_roots: list[Path], *, max_attempts: int) -> list[LocalFileAttempt]:
    by_modality: dict[str, list[LocalFileAttempt]] = {}
    seen: set[str] = set()
    for root in search_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*"), key=lambda item: str(item)):
            modality = EXTENSION_MODALITIES.get(path.suffix.lower())
            resolved = str(path.resolve())
            if not path.is_file() or modality is None or resolved in seen:
                continue
            by_modality.setdefault(modality, []).append(LocalFileAttempt(path=path, modality=modality))
            seen.add(resolved)
    return _round_robin_attempts(by_modality, max_attempts=max_attempts)


def _round_robin_attempts(by_modality: dict[str, list[LocalFileAttempt]], *, max_attempts: int) -> list[LocalFileAttempt]:
    attempts: list[LocalFileAttempt] = []
    modalities = sorted(by_modality)
    index = 0
    while len(attempts) < max_attempts:
        added = False
        for modality in modalities:
            rows = by_modality[modality]
            if index >= len(rows):
                continue
            attempts.append(rows[index])
            added = True
            if len(attempts) >= max_attempts:
                return attempts
        if not added:
            return attempts
        index += 1
    return attempts


def _search_roots(evidence: Path, local_data_root: Path | None) -> list[Path]:
    if local_data_root is not None:
        return [local_data_root]
    return [Path("artifacts/w3-public-image-heldout"), Path("artifacts/w4-faceforensics-c23-heldout"), Path("artifacts/w5-in-the-wild-heldout"), evidence]


def _source_artifacts(evidence: Path) -> dict[str, object]:
    return {
        "dataset_matrix": str(evidence / "dataset-matrix.json"),
        "w3_public_data_acquisition": str(evidence / "w3-public-data-acquisition.json"),
        "leakage_report": str(evidence / "leakage-report.json"),
    }


def _limitations(max_attempts: int, validation_rows: list[dict[str, object]], search_roots: list[Path]) -> list[str]:
    limitations = [
        "W13 records bounded local public-data attempts only; it does not upload media or use credentials.",
        "W13 public benchmark farm is accounting-only, is not a performance uplift, and does not improve detector accuracy.",
        "Commercial-grade reliability remains blocked until required modality failures are repaired and retested.",
    ]
    if len(validation_rows) < max_attempts:
        limitations.append(f"Local public data allowed fewer than {max_attempts} distinct file attempts; search_roots={[str(root) for root in search_roots]}.")
    return limitations


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _write_failures_markdown(path: Path, payload: dict[str, object]) -> None:
    lines = ["# Public Failures And Fixes", "", "## Failure Records"]
    for row in object_rows(payload.get("failure_records")):
        lines.append(
            f"- {row['dataset']}: {row['failure_class']} | citation: {row['citation_url']} | "
            f"reproducible_command: `{row['reproducible_command']}` | "
            f"reproducible_step: {row['reproducible_step']} | "
            f"follow_up_fix_task: {row['follow_up_fix_task']}"
        )
    lines.extend(["", "## Repair Records"])
    for row in object_rows(payload.get("repair_records")):
        lines.append(f"- {row['dataset']}: retested={row['retested']} | command: `{row['retest_command']}`")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
