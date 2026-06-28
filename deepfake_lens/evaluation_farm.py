from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .benchmark import attach_manifest_validation, run_benchmark
from .benchmark_suite import build_leave_one_dataset_out_report
from .datasets import validate_split_manifest
from .evaluation_farm_cache import build_dataset_cache_manifest
from .evaluation_farm_trends import build_trend_gate
from .json_types import object_rows, object_value, string_list


WATCHLIST_NOTES = [
    "AI-GenBench: watch leaderboard/generator drift and import only license-compatible splits.",
    "Microsoft-Northwestern-WITNESS: evaluation-only/manual-gated until source terms permit automation.",
    "Celeb-DF++ and DeepfakeBench-style packs: keep face/video held-out splits separate from training.",
    "ASVspoof, MLAAD, and WaveFake: audio packs require codec/channel robustness before strong claims.",
    "Hugging Face datasets: cache hashes and upstream terms before scheduled runs.",
]


def load_evaluation_farm_config(path: Path | str) -> dict[str, object]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("evaluation farm config must be a JSON object")
    return {str(key): value for key, value in payload.items()}


def build_evaluation_farm_report(
    config: dict[str, object],
    *,
    current_benchmarks: dict[str, object] | None = None,
    previous_report: dict[str, object] | None = None,
    tolerance: float = 0.02,
) -> dict[str, object]:
    generated_at = datetime.now(timezone.utc).isoformat()
    mode = _mode(config)
    packs = _packs(config)
    benchmarks = (
        object_rows(current_benchmarks.get("benchmarks")) if current_benchmarks is not None else _run_pack_benchmarks(config, packs, generated_at)
    )
    cache_manifest = build_dataset_cache_manifest(config)
    coverage = _coverage(config, packs)
    trend_gate = build_trend_gate(config, {"benchmarks": benchmarks}, previous_report or {}, tolerance=tolerance)
    leave_one_dataset_out = build_leave_one_dataset_out_report(config, benchmarks)
    blockers = _blockers(coverage, trend_gate, leave_one_dataset_out)
    return {
        "version": "evaluation-farm-report-v1",
        "status": "pass" if not blockers else "blocked",
        "mode": mode,
        "generated_at": generated_at,
        "freshness_gate": "fresh",
        "blockers": blockers,
        "claimed_modalities": string_list(config.get("claimed_modalities")),
        "coverage": coverage,
        "trend_gate": trend_gate,
        "leave_one_dataset_out": leave_one_dataset_out,
        "cache_manifest": cache_manifest,
        "benchmarks": benchmarks,
        "readiness_input_policy": {
            "fresh_only": True,
            "policy": "readiness consumes only fresh benchmark artifacts from the current evaluation farm run",
            "allowed_artifact_ids": [str(row.get("artifact_id", "")) for row in benchmarks],
            "evaluation_only_training_allowed": False,
        },
        "watchlist_notes": WATCHLIST_NOTES,
    }


def write_evaluation_farm_outputs(
    config_path: Path | str,
    *,
    json_out: Path | str,
    md_out: Path | str | None = None,
    cache_out: Path | str | None = None,
    previous_path: Path | str | None = None,
    tolerance: float = 0.02,
) -> dict[str, object]:
    config = load_evaluation_farm_config(config_path)
    previous = _read_optional_json(previous_path)
    payload = build_evaluation_farm_report(config, previous_report=previous, tolerance=tolerance)
    _write_json(json_out, payload)
    if md_out is not None:
        _write_markdown(md_out, payload)
    if cache_out is not None:
        _write_json(cache_out, object_value(payload.get("cache_manifest")))
    return payload


def _run_pack_benchmarks(config: dict[str, object], packs: list[dict[str, object]], generated_at: str) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    pixel_modes = string_list(config.get("pixel_modes")) or ["off"]
    max_files = _optional_int(config.get("max_files"))
    for pack in packs:
        root = Path(str(pack.get("root", ""))).expanduser()
        manifest = Path(str(pack.get("manifest", ""))).expanduser()
        validation = validate_split_manifest(manifest, root=root)
        benchmark = run_benchmark(
            root,
            pixel_modes=pixel_modes,
            model_paths=[None],
            manifest_path=manifest,
            max_files=max_files,
            split=str(pack.get("split", "")) or None,
        )
        benchmark = attach_manifest_validation(benchmark, validation)
        benchmark["pack_name"] = str(pack.get("name", ""))
        benchmark["modality"] = str(pack.get("modality", ""))
        benchmark["role"] = str(pack.get("role", ""))
        benchmark["artifact_id"] = f"{pack.get('name', '')}:{generated_at}"
        benchmark["generated_at"] = generated_at
        rows.append(benchmark)
    return rows


def _coverage(config: dict[str, object], packs: list[dict[str, object]]) -> dict[str, object]:
    coverage: dict[str, object] = {}
    for modality in string_list(config.get("claimed_modalities")):
        trainable = [pack for pack in packs if pack.get("modality") == modality and pack.get("role") == "trainable"]
        heldout = [pack for pack in packs if pack.get("modality") == modality and pack.get("role") == "held-out"]
        blockers: list[str] = []
        if not trainable:
            blockers.append("missing_trainable_pack")
        if not heldout:
            blockers.append("missing_heldout_pack")
        coverage[modality] = {
            "status": "pass" if not blockers else "blocked",
            "trainable_packs": len(trainable),
            "heldout_packs": len(heldout),
            "blockers": blockers,
        }
    return coverage


def _blockers(coverage: dict[str, object], trend_gate: dict[str, object], leave_one_dataset_out: dict[str, object]) -> list[str]:
    blockers = [f"{modality}:{item}" for modality, row in coverage.items() for item in string_list(object_value(row).get("blockers"))]
    blockers.extend(string_list(trend_gate.get("blockers")))
    if trend_gate.get("status") == "fail" and not trend_gate.get("blockers"):
        blockers.extend(string_list(trend_gate.get("declines")))
    lodo = object_value(leave_one_dataset_out.get("aggregate"))
    if leave_one_dataset_out.get("aggregate_status") == "blocked_when_any_required_lane_fails":
        blockers.extend(f"lodo:{item}" for item in string_list(lodo.get("blockers")))
    return sorted(blockers)


def _packs(config: dict[str, object]) -> list[dict[str, object]]:
    return object_rows(config.get("packs"))


def _mode(config: dict[str, object]) -> str:
    mode = str(config.get("mode") or "manual")
    if mode not in {"manual", "scheduled"}:
        raise ValueError("evaluation farm mode must be manual or scheduled")
    return mode


def _read_optional_json(path: Path | str | None) -> dict[str, object]:
    if path is None:
        return {}
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return object_value(payload)


def _optional_int(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip():
        return int(value)
    return None


def _write_json(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    _ = output.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _write_markdown(path: Path | str, payload: dict[str, object]) -> None:
    lines = ["# Evaluation Farm", "", f"- Status: `{payload.get('status')}`", f"- Mode: `{payload.get('mode')}`", "- Policy: readiness consumes only fresh benchmark artifacts", "", "## Coverage"]
    for modality, row in object_value(payload.get("coverage")).items():
        data = object_value(row)
        lines.append(f"- {modality}: {data.get('status')} trainable={data.get('trainable_packs')} heldout={data.get('heldout_packs')}")
    trend_gate = object_value(payload.get("trend_gate"))
    lines.extend(["", "## Trend Gate", f"- Status: `{trend_gate.get('status')}`", f"- Readiness uplift allowed: `{trend_gate.get('readiness_uplift_allowed', True)}`"])
    for row in object_rows(trend_gate.get("rows")):
        metrics = object_value(row.get("metrics"))
        deltas: list[str] = []
        for label, metric in [("recall", "recall"), ("FPR", "false_positive_rate"), ("AUROC", "auroc"), ("AP", "average_precision"), ("EER", "equal_error_rate"), ("samples", "samples")]:
            delta = object_value(metrics.get(metric)).get("delta")
            deltas.append(f"{label}={delta}")
        lines.append(f"- {row.get('modality')}:{row.get('dataset')} status={row.get('status')} delta({', '.join(deltas)})")
    lodo = object_value(payload.get("leave_one_dataset_out"))
    if bool(lodo.get("enabled")):
        aggregate = object_value(lodo.get("aggregate"))
        lines.extend(
            [
                "",
                "## Leave-One-Dataset-Out",
                f"- Status: `{lodo.get('aggregate_status')}`",
                f"- Claimable: `{aggregate.get('claimable')}`",
                f"- Blockers: `{', '.join(string_list(aggregate.get('blockers')))}`",
            ]
        )
    lines.extend(["", "## Watchlist"])
    lines.extend(f"- {note}" for note in string_list(payload.get("watchlist_notes")))
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    _ = output.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
