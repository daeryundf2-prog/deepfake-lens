from __future__ import annotations

import json
from pathlib import Path

from .datasets import load_dataset_manifest


def build_model_data_card(
    *,
    model_path: Path | str,
    source_eval_path: Path | str | None = None,
    benchmark_path: Path | str | None = None,
    manifest_path: Path | str | None = None,
) -> dict[str, object]:
    model_payload = _read_json(model_path)
    source_eval = _read_json(source_eval_path) if source_eval_path else {}
    benchmark = _read_json(benchmark_path) if benchmark_path else {}
    manifest_summary = _manifest_summary(manifest_path) if manifest_path else {}
    allowed, forbidden, required = _claim_lists(model_payload, source_eval, benchmark)
    return {
        "version": "deepfake-lens-model-data-card-v1",
        "model": _model_summary(model_path, model_payload),
        "data": {
            "manifest_path": str(manifest_path) if manifest_path else "",
            "summary": manifest_summary,
        },
        "evaluation": _evaluation_summary(source_eval_path, source_eval, benchmark_path, benchmark),
        "claims": {
            "allowed": allowed,
            "forbidden": forbidden,
            "required_evidence": required,
        },
        "limitations": _limitations(model_payload, source_eval, benchmark),
    }


def write_model_data_card(
    path: Path | str,
    *,
    model_path: Path | str,
    source_eval_path: Path | str | None = None,
    benchmark_path: Path | str | None = None,
    manifest_path: Path | str | None = None,
) -> dict[str, object]:
    payload = build_model_data_card(
        model_path=model_path,
        source_eval_path=source_eval_path,
        benchmark_path=benchmark_path,
        manifest_path=manifest_path,
    )
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_model_data_card_markdown(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    model = _dict_value(payload.get("model"))
    evaluation = _dict_value(payload.get("evaluation"))
    claims = _dict_value(payload.get("claims"))
    lines = [
        "# Deepfake Lens Model/Data Card",
        "",
        f"- Model path: `{model.get('path', '')}`",
        f"- Model type: `{model.get('type', '')}`",
        f"- Ready: `{model.get('ready', False)}`",
        f"- Source classes: {', '.join(_string_list(model.get('classes')))}",
        "",
        "## Evaluation",
        "",
    ]
    for key, value in evaluation.items():
        if isinstance(value, (str, int, float, bool)):
            lines.append(f"- {key}: {value}")
    lines.extend(["", "## Allowed Claims", ""])
    for item in _string_list(claims.get("allowed")):
        lines.append(f"- {item}")
    lines.extend(["", "## Forbidden Claims", ""])
    for item in _string_list(claims.get("forbidden")):
        lines.append(f"- {item}")
    lines.extend(["", "## Required Evidence", ""])
    for item in _string_list(claims.get("required_evidence")):
        lines.append(f"- {item}")
    lines.extend(["", "## Limitations", ""])
    for item in _string_list(payload.get("limitations")):
        lines.append(f"- {item}")
    output.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _read_json(path: Path | str | None) -> dict[str, object]:
    if not path:
        return {}
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return _dict_value(payload)


def _model_summary(path: Path | str, payload: dict[str, object]) -> dict[str, object]:
    classes = _dict_value(payload.get("classes"))
    asset_validation = _dict_value(payload.get("asset_inventory_validation"))
    contract = _dict_value(payload.get("profile_contract"))
    return {
        "path": str(path),
        "type": str(payload.get("type", payload.get("runtime", "unknown"))),
        "name": str(payload.get("name", "")),
        "candidate_key": str(payload.get("candidate_key", "")),
        "source_url": str(payload.get("source_url", "")),
        "runtime": str(payload.get("runtime", "")),
        "ready": bool(payload.get("ready", False)),
        "ready_blockers": _string_list(payload.get("ready_blockers")),
        "enabled": bool(payload.get("enabled", False)),
        "checkpoint_sha256": str(payload.get("checkpoint_sha256", "")),
        "profile_contract": contract,
        "asset_inventory_validation": asset_validation,
        "claim_ceiling": str(contract.get("claim_ceiling", "")) if contract else "",
        "classes": sorted(classes),
        "class_count": len(classes),
        "training_scope": _dict_value(payload.get("training_scope")),
        "reject_policy": _dict_value(payload.get("reject_policy")),
    }


def _manifest_summary(path: Path | str | None) -> dict[str, object]:
    if not path:
        return {}
    try:
        summary, _ = load_dataset_manifest(path)
    except (OSError, ValueError, json.JSONDecodeError):
        return {"path": str(path), "available": False}
    payload = summary.to_json()
    payload["available"] = True
    return payload


def _evaluation_summary(
    source_eval_path: Path | str | None,
    source_eval: dict[str, object],
    benchmark_path: Path | str | None,
    benchmark: dict[str, object],
) -> dict[str, object]:
    metrics = _dict_value(source_eval.get("metrics"))
    scope = _dict_value(source_eval.get("evaluation_scope"))
    open_set = _dict_value(source_eval.get("open_set"))
    calibration = _dict_value(source_eval.get("calibration_metrics"))
    gate = _dict_value(source_eval.get("heldout_claim_gate"))
    robustness = _dict_value(gate.get("robustness_transform_report"))
    return {
        "source_eval_path": str(source_eval_path) if source_eval_path else "",
        "benchmark_path": str(benchmark_path) if benchmark_path else "",
        "source_eval_samples": _int_value(source_eval.get("samples")),
        "resubstitution": bool(scope.get("resubstitution", False)),
        "heldout_claim_gate_available": bool(gate),
        "heldout_claim_gate_passed": bool(gate.get("source_attribution_allowed", False)),
        "source_claim_ceiling": str(gate.get("max_allowed_claim", "")),
        "robustness_transform_report_available": bool(robustness.get("available", False)),
        "robustness_transform_report_passed": bool(robustness.get("passed", False)),
        "top1_accuracy": metrics.get("top1_accuracy"),
        "open_set_false_attribution_rate": metrics.get("open_set_false_attribution_rate"),
        "unseen_samples": open_set.get("unseen_samples"),
        "source_expected_calibration_error": calibration.get("expected_calibration_error"),
        "source_brier_score": calibration.get("brier_score"),
        "benchmark_rows": len(_list_value(benchmark.get("rows"))),
    }


def _claim_lists(model: dict[str, object], source_eval: dict[str, object], benchmark: dict[str, object]) -> tuple[list[str], list[str], list[str]]:
    ready = bool(model.get("ready", False))
    scope = _dict_value(source_eval.get("evaluation_scope"))
    metrics = _dict_value(source_eval.get("metrics"))
    gate = _dict_value(source_eval.get("heldout_claim_gate"))
    has_eval = bool(source_eval)
    non_resubstitution = has_eval and not bool(scope.get("resubstitution", True))
    gate_passed = bool(gate.get("source_attribution_allowed", False))
    has_benchmark = bool(_list_value(benchmark.get("rows")))
    allowed = ["Local smoke-test execution and artifact format validation."]
    if ready and non_resubstitution and gate_passed:
        allowed.append("Closed-set source-attribution performance on the documented held-out manifest.")
    if ready and non_resubstitution and gate_passed and metrics.get("open_set_false_attribution_rate") is not None:
        allowed.append("Open-set rejection behavior for unseen source labels present in the evaluation manifest.")
    if has_benchmark:
        allowed.append("Benchmark matrix comparison for the exact recorded dataset/model/profile rows.")
    forbidden = [
        "Do not claim pixel-only source attribution proves the exact generator for arbitrary stripped images.",
        "Do not claim watermark or C2PA verification unless an official verifier artifact is present.",
        "Do not claim production readiness from smoke tests, resubstitution, or missing benchmark rows.",
    ]
    if not ready:
        forbidden.append("Do not make source-attribution claims while the model ready flag is false.")
    if has_eval and not non_resubstitution:
        forbidden.append("Do not use same-manifest/root source-eval metrics as claimable validation.")
    if has_eval and not gate:
        forbidden.append("Do not make source-attribution claims from source-eval artifacts that lack heldout_claim_gate.")
    if has_eval and gate and not gate_passed:
        forbidden.append("Do not make source-attribution claims until heldout_claim_gate.source_attribution_allowed is true.")
    required = [
        "Ready model profile with recorded ready_blockers.",
        "Held-out source-eval artifact with evaluation_scope.resubstitution=false.",
        "heldout_claim_gate.source_attribution_allowed=true before source-attribution claims.",
        "Open-set metrics when claiming unseen-generator handling.",
        "Source robustness transform report before stronger source-attribution wording.",
        "Benchmark rows and data/license/provenance records before release claims.",
    ]
    return allowed, forbidden, required


def _limitations(model: dict[str, object], source_eval: dict[str, object], benchmark: dict[str, object]) -> list[str]:
    limitations = _string_list(model.get("limitations"))
    if not source_eval:
        limitations.append("No source-eval artifact was provided.")
    if not benchmark:
        limitations.append("No benchmark artifact was provided.")
    limitations.append("This card documents local evidence; it does not certify authenticity, copyright status, or identity.")
    return limitations


def _dict_value(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _list_value(value: object) -> list[object]:
    if not isinstance(value, list):
        return []
    return [item for item in value]


def _string_list(value: object) -> list[str]:
    return [str(item) for item in _list_value(value)]


def _int_value(value: object) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float | str):
        try:
            return int(float(value))
        except ValueError:
            return 0
    return 0
