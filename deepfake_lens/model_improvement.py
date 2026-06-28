from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .model_registry import list_detector_candidates
from .public_report import build_public_smoke_report


PRIMARY_SEQUENCE = (
    "aide-iclr-2025",
    "cospy-cvpr-2025",
    "bfree-cvpr-2025",
    "nonescape-2026",
    "dda-neurips-2025",
    "spai-cvpr-2025",
    "fsd-cvpr-2025",
    "lida-cvpr-2026",
    "d3qe-iccv-2025",
    "clide-wacv-2026",
    "mdmf-2026",
)

REFERENCE_SEQUENCE = (
    "ntire-2026-robust-wild",
    "hedge-ntire-2026",
    "lpt-ntire-2026",
    "mirage-aaai-2026",
    "out-of-box-benchmark-2026",
    "aigi-det-calib-aaai-2026",
)

PRIMARY_P0 = {
    "aide-iclr-2025",
    "cospy-cvpr-2025",
    "bfree-cvpr-2025",
    "nonescape-2026",
    "dda-neurips-2025",
    "spai-cvpr-2025",
    "fsd-cvpr-2025",
}


def build_model_improvement_plan(
    *,
    public_smoke_path: Path | str | None = None,
    eval_path: Path | str | None = None,
    source_eval_path: Path | str | None = None,
    benchmark_path: Path | str | None = None,
    artifact_root: Path | str = Path("artifacts/model-improvement"),
) -> dict[str, Any]:
    public_smoke = _public_smoke(public_smoke_path, eval_path)
    evaluation = _read_json_optional(eval_path)
    source_eval = _read_json_optional(source_eval_path)
    benchmark = _read_json_optional(benchmark_path)
    artifact_path = Path(artifact_root)
    candidates = _candidate_map()
    missed_generators, partial_generators, weak_generators = _generator_gaps(public_smoke)
    metrics = _metrics(public_smoke, evaluation)
    source_metrics = _source_metrics(source_eval)
    rows = _candidate_rows(
        candidates,
        missed_generators=missed_generators,
        partial_generators=partial_generators,
        source_metrics=source_metrics,
    )
    return {
        "version": "deepfake-lens-model-improvement-plan-v1",
        "artifact_root": str(artifact_path),
        "inputs": {
            "public_smoke": str(public_smoke_path) if public_smoke_path else "",
            "eval": str(eval_path) if eval_path else "",
            "source_eval": str(source_eval_path) if source_eval_path else "",
            "benchmark": str(benchmark_path) if benchmark_path else "",
        },
        "current_baseline": {
            "metrics": metrics,
            "source_metrics": source_metrics,
            "benchmark_best": _benchmark_best(benchmark),
            "missed_generators": missed_generators,
            "partial_generators": partial_generators,
            "weak_generators": weak_generators,
            "diagnosis": _diagnosis(metrics, source_metrics, missed_generators),
        },
        "priority_order": rows,
        "reference_targets": [_reference_row(candidates, key) for key in REFERENCE_SEQUENCE if key in candidates],
        "implementation_commands": _commands(artifact_path),
        "acceptance_gates": [
            "External model coverage >= 95% on the evaluated image rows.",
            "Public AIGC smoke recall >= 0.65 at false-positive rate <= 0.05.",
            "No generator group with at least 3 positive samples has recall 0.",
            "Held-out source-eval has resubstitution=false, top1_accuracy >= 0.45, and classified_rate >= 0.50 before source claims.",
            "Benchmark rows include AUROC, average precision, TPR@FPR, and calibration report for the target dataset.",
        ],
        "next_loop": [
            "Write the profile pack and fill checkpoint/repo fields for AIDE, CO-SPY, B-Free, Nonescape, DDA, SPAI, and FSD.",
            "Run models --check-profile for every profile; unavailable profiles must fail closed.",
            "Run benchmark with strong-open-detectors and source-attribution stacks, then compare external_model_coverage, AUROC, AP, recall, and FPR.",
            "Mine false negatives by generator and add them to a held-out review manifest.",
            "Repeat benchmark after every adapter change; only promote a profile when the held-out gates pass.",
        ],
    }


def write_model_improvement_plan(path: Path | str, **kwargs: Any) -> dict[str, Any]:
    payload = build_model_improvement_plan(**kwargs)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_model_improvement_markdown(path: Path | str, payload: dict[str, Any]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    baseline = payload.get("current_baseline", {}) if isinstance(payload.get("current_baseline"), dict) else {}
    rows = payload.get("priority_order", []) if isinstance(payload.get("priority_order"), list) else []
    commands = payload.get("implementation_commands", []) if isinstance(payload.get("implementation_commands"), list) else []
    lines = [
        "# Deepfake Lens Model Improvement Plan",
        "",
        f"- Artifact root: `{payload.get('artifact_root', '')}`",
        f"- Missed generators: {', '.join(str(item) for item in baseline.get('missed_generators', [])) or 'none'}",
        f"- Partial generators: {', '.join(str(item) for item in baseline.get('partial_generators', [])) or 'none'}",
        f"- Diagnosis: {baseline.get('diagnosis', '')}",
        "",
        "## Priority Order",
        "",
        "| Priority | Candidate | Task | Why now | Runtime | Source |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        if not isinstance(row, dict):
            continue
        lines.append(
            "| {priority} | {key} | {task} | {reason} | {runtime} | {source} |".format(
                priority=row.get("priority", ""),
                key=row.get("key", ""),
                task=row.get("task", ""),
                reason=str(row.get("why_now", "")).replace("|", "/"),
                runtime=row.get("runtime", ""),
                source=row.get("source_url", ""),
            )
        )
    lines.extend(["", "## Commands", ""])
    lines.extend(f"```sh\n{command}\n```" for command in commands)
    lines.extend(["", "## Acceptance Gates", ""])
    gates = payload.get("acceptance_gates", []) if isinstance(payload.get("acceptance_gates"), list) else []
    lines.extend(f"- {gate}" for gate in gates)
    output.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _public_smoke(public_smoke_path: Path | str | None, eval_path: Path | str | None) -> dict[str, Any]:
    if public_smoke_path:
        return _read_json(public_smoke_path)
    if eval_path:
        return build_public_smoke_report(eval_path)
    return {}


def _candidate_map() -> dict[str, dict[str, Any]]:
    payload = list_detector_candidates()
    raw_rows = payload.get("candidates")
    rows = raw_rows if isinstance(raw_rows, list) else []
    candidates: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict) or not row.get("key"):
            continue
        candidates[str(row.get("key"))] = row
    return candidates


def _generator_gaps(public_smoke: dict[str, Any]) -> tuple[list[str], list[str], list[dict[str, Any]]]:
    rows = public_smoke.get("generators", []) if isinstance(public_smoke.get("generators"), list) else []
    missed = []
    partial = []
    weak = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        generator = str(row.get("generator", "")).strip()
        if not generator:
            continue
        status = str(row.get("status", ""))
        if status == "not_detected":
            missed.append(generator)
        elif status == "partial":
            partial.append(generator)
        missed_count = int(row.get("missed_recommended_threshold", 0) or 0)
        if missed_count:
            weak.append(
                {
                    "generator": generator,
                    "status": status,
                    "samples": int(row.get("samples", 0) or 0),
                    "missed": missed_count,
                    "average_score": float(row.get("average_score", 0.0) or 0.0),
                }
            )
    weak.sort(key=lambda row: (-int(row["missed"]), float(row["average_score"]), str(row["generator"])))
    return sorted(missed), sorted(partial), weak


def _metrics(public_smoke: dict[str, Any], evaluation: dict[str, Any]) -> dict[str, Any]:
    metrics = public_smoke.get("metrics") if isinstance(public_smoke.get("metrics"), dict) else evaluation.get("metrics")
    recommended = (
        public_smoke.get("metrics_at_recommended_threshold")
        if isinstance(public_smoke.get("metrics_at_recommended_threshold"), dict)
        else evaluation.get("metrics_at_recommended_threshold")
    )
    return {
        "active_threshold": _compact_metrics(metrics if isinstance(metrics, dict) else {}),
        "recommended_threshold": _compact_metrics(recommended if isinstance(recommended, dict) else {}),
        "pixel_coverage": public_smoke.get("pixel_coverage", evaluation.get("pixel_coverage", {})),
        "external_model_coverage": evaluation.get("external_model_coverage", {}),
    }


def _source_metrics(source_eval: dict[str, Any]) -> dict[str, Any]:
    metrics = source_eval.get("metrics", {}) if isinstance(source_eval.get("metrics"), dict) else {}
    scope = source_eval.get("evaluation_scope", {}) if isinstance(source_eval.get("evaluation_scope"), dict) else {}
    return {
        "ready": bool(source_eval.get("ready", False)),
        "resubstitution": bool(scope.get("resubstitution", False)),
        "top1_accuracy": metrics.get("top1_accuracy"),
        "top3_accuracy": metrics.get("top3_accuracy"),
        "classified_rate": metrics.get("classified_rate"),
        "unknown_reject_rate": metrics.get("unknown_reject_rate"),
    }


def _candidate_rows(
    candidates: dict[str, dict[str, Any]],
    *,
    missed_generators: list[str],
    partial_generators: list[str],
    source_metrics: dict[str, Any],
) -> list[dict[str, Any]]:
    rows = []
    for index, key in enumerate(PRIMARY_SEQUENCE, start=1):
        candidate = candidates.get(key)
        if not candidate:
            continue
        rows.append(
            {
                "rank": index,
                "priority": "P0" if key in PRIMARY_P0 else "P1",
                "key": key,
                "name": candidate.get("name", ""),
                "task": candidate.get("task", ""),
                "runtime": _runtime_for(key),
                "source_url": candidate.get("source_url", ""),
                "why_now": _why_now(key, missed_generators, partial_generators, source_metrics),
                "expected_gain": _expected_gain(key),
                "validation": [
                    "models --check-profile must report available=true on local images before scoring claims.",
                    "benchmark row must show external_model_coverage >= 0.95.",
                    "Compare held-out AUROC/AP/TPR@FPR against the current local heuristic baseline.",
                ],
            }
        )
    return rows


def _reference_row(candidates: dict[str, dict[str, Any]], key: str) -> dict[str, Any]:
    candidate = candidates[key]
    return {
        "key": key,
        "name": candidate.get("name", ""),
        "task": candidate.get("task", ""),
        "source_url": candidate.get("source_url", ""),
        "use": "benchmark target, not a score source, until code/checkpoint/license are locally verified",
    }


def _commands(artifact_path: Path) -> list[str]:
    profiles = artifact_path / "profiles"
    stack = profiles / "strong-open-detectors-stack.json"
    return [
        f"python -m deepfake_lens models --profile-pack-dir {profiles} --checkpoint-dir models --allow-external-command",
        f"python -m deepfake_lens models --check-profile {profiles / 'nonescape-2026-runtime-profile.json'} --check-image data/raw --check-out {artifact_path / 'nonescape-check.json'}",
        f"python -m deepfake_lens benchmark data/raw --pixel-modes off,deep --model-path {stack} --json-out {artifact_path / 'benchmark.json'} --md-out {artifact_path / 'benchmark.md'}",
        f"python -m deepfake_lens public-smoke-report --eval {artifact_path / 'benchmark-eval.json'} --out {artifact_path / 'public-smoke.json'} --md-out {artifact_path / 'public-smoke.md'}",
    ]


def _diagnosis(metrics: dict[str, Any], source_metrics: dict[str, Any], missed_generators: list[str]) -> str:
    active = metrics.get("active_threshold", {}) if isinstance(metrics.get("active_threshold"), dict) else {}
    auroc = active.get("auroc")
    source_top1 = source_metrics.get("top1_accuracy")
    pieces = []
    if missed_generators:
        pieces.append("generator recall gaps remain; local heuristic needs model-backed scores")
    if auroc is not None and float(auroc) < 0.8:
        pieces.append("ranking quality is below a claimable detector target")
    if source_top1 is not None and float(source_top1) < 0.45:
        pieces.append("source attribution is not strong enough for generator claims")
    return "; ".join(pieces) or "baseline is ready for external profile comparison"


def _why_now(key: str, missed: list[str], partial: list[str], source_metrics: dict[str, Any]) -> str:
    gap_text = ", ".join([*missed[:4], *partial[:2]])
    if key == "aide-iclr-2025":
        return f"first broad binary neural baseline for public AIGC misses ({gap_text or 'no named misses'})"
    if key == "cospy-cvpr-2025":
        return "semantic plus artifact fusion directly targets compression and unseen-object failures"
    if key == "bfree-cvpr-2025":
        return "bias-free training recipe reduces dataset shortcut risk before local fine-tuning"
    if key == "nonescape-2026":
        return "fast open ONNX candidate for immediate local checks before heavier external repos"
    if key == "dda-neurips-2025":
        return "recent generalization-focused detector reports strong cross-benchmark behavior"
    if key == "spai-cvpr-2025":
        return "spectral real-image modeling complements pixel heuristics on high-resolution and recompressed images"
    if key == "fsd-cvpr-2025":
        if source_metrics.get("top1_accuracy") is not None:
            return f"open-set source attribution candidate; current top1={source_metrics.get('top1_accuracy')}"
        return "adds source attribution and zero-shot detection instead of binary-only scoring"
    if key == "lida-cvpr-2026":
        return "retrieval-based attribution can reduce forced closed-set generator guesses"
    if key == "d3qe-iccv-2025":
        return "specialist coverage for autoregressive image generators that binary diffusion detectors may miss"
    if key == "clide-wacv-2026":
        return "zero-shot CLIP likelihood path for unseen domains and new generators"
    if key == "mdmf-2026":
        return "patch-distribution method targets local micro-defects that image-level pooling can hide"
    return "research-backed detector candidate"


def _expected_gain(key: str) -> str:
    gains = {
        "aide-iclr-2025": "raise binary recall from heuristic baseline and expose Chameleon-style failures",
        "cospy-cvpr-2025": "improve robustness under lossy formats through semantic/artifact fusion",
        "bfree-cvpr-2025": "reduce bias and improve calibration on social-media or edited examples",
        "nonescape-2026": "add a fast local open-source ONNX detector to raise external-model coverage quickly",
        "dda-neurips-2025": "improve cross-generator and in-the-wild generalization on public benchmarks",
        "spai-cvpr-2025": "add frequency/spectral evidence with any-resolution handling",
        "fsd-cvpr-2025": "add zero-shot detection plus open-set source/source-score outputs",
        "lida-cvpr-2026": "add retrieval-based source attribution with few-shot gallery adaptation",
        "d3qe-iccv-2025": "add AR-generator coverage for VAR, Janus-Pro, RAR, Switti, and LlamaGen-style outputs",
        "clide-wacv-2026": "cover domains where trained binary detectors flip across generators",
        "mdmf-2026": "add local distribution checks and improve patch/localization review",
    }
    return gains.get(key, "improve external detector comparison")


def _runtime_for(key: str) -> str:
    if key == "fsd-cvpr-2025":
        return "fsd optional python runtime"
    if key == "nonescape-2026":
        return "onnx profile"
    if key in {"aide-iclr-2025", "cospy-cvpr-2025", "bfree-cvpr-2025", "dda-neurips-2025", "spai-cvpr-2025", "lida-cvpr-2026", "d3qe-iccv-2025", "clide-wacv-2026"}:
        return "external-command profile"
    return "research profile"


def _benchmark_best(benchmark: dict[str, Any]) -> dict[str, Any]:
    best = benchmark.get("best", {}) if isinstance(benchmark.get("best"), dict) else {}
    return {
        "name": best.get("name", ""),
        "auroc": best.get("auroc"),
        "average_precision": best.get("average_precision"),
        "recall": best.get("recall"),
        "false_positive_rate": best.get("false_positive_rate"),
    }


def _compact_metrics(metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        key: metrics.get(key)
        for key in (
            "samples",
            "accuracy",
            "precision",
            "recall",
            "false_positive_rate",
            "auroc",
            "average_precision",
            "tpr_at_fpr_5pct",
            "expected_calibration_error",
        )
        if key in metrics
    }


def _read_json_optional(path: Path | str | None) -> dict[str, Any]:
    return _read_json(path) if path else {}


def _read_json(path: Path | str) -> dict[str, Any]:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"cannot read JSON: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON: {path}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"JSON must be an object: {path}")
    return payload
