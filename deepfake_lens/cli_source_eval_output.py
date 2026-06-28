from __future__ import annotations

from .cli_shared import *
from .cli_value_parsers import _parse_csv

def _source_eval_missing_model_payload(
    folder: Path,
    *,
    manifest_path: Path | None,
    holdout_manifest_path: Path | None,
    split: str | None,
) -> dict[str, object]:
    blocker = "source_model_required"
    split_filter = _parse_csv(split) if split else []
    open_set_gate = {
        "version": "source-open-set-gate-v1",
        "passed": False,
        "blockers": [blocker],
        "observed": {
            "unseen_samples": 0,
            "false_attribution_rate": 0.0,
            "unknown_recall": 0.0,
        },
    }
    heldout_claim_gate = {
        "version": "source-attribution-heldout-claim-gate-v1",
        "source_attribution_allowed": False,
        "max_allowed_claim": "source_hint",
        "claim_wording": "source hint",
        "blockers": [blocker],
    }
    return {
        "version": "source-attribution-eval-v1",
        "available": False,
        "status": "blocked",
        "blocked": True,
        "blockers": [blocker],
        "model_path": "",
        "manifest_path": str(holdout_manifest_path or manifest_path or ""),
        "holdout_manifest_path": str(holdout_manifest_path) if holdout_manifest_path else "",
        "ready": False,
        "ready_blockers": [blocker],
        "evaluation_scope": {
            "training_manifest_path": "",
            "evaluation_manifest_path": str(holdout_manifest_path or manifest_path or ""),
            "training_root": "",
            "evaluation_root": str(folder),
            "training_split_filter": [],
            "evaluation_split_filter": split_filter,
            "holdout": bool(holdout_manifest_path),
            "resubstitution": False,
            "warning": "source-eval did not run source attribution because --model was omitted.",
        },
        "samples": 0,
        "known_sources": [],
        "open_set_classes": {
            "known": [],
            "unknown_open_set": [],
            "policy": "No known generator can be named when the source attribution model is unavailable.",
        },
        "source_evaluation_record": {
            "version": "source-evaluation-record-v1",
            "top1_accuracy": None,
            "top3_accuracy": None,
            "macro_f1": None,
            "unknown_recall": None,
            "false_attribution_rate": None,
            "calibration": {},
            "abstention_coverage": 0.0,
            "open_set_gate": open_set_gate,
        },
        "open_set": {
            "known_sources": [],
            "unseen_source_labels": [],
            "known_samples": 0,
            "unseen_samples": 0,
            "false_attribution_rate": 0.0,
        },
        "open_set_gate": open_set_gate,
        "abstention_gate": {
            "version": "source-abstention-gate-v1",
            "passed": False,
            "confidence_threshold": 1.0,
            "coverage": 0.0,
            "blockers": [blocker],
        },
        "heldout_claim_gate": heldout_claim_gate,
        "source_claim_policy": {
            "version": "source-claim-policy-v1",
            "allowed": False,
            "claim_ceiling": "source_hint",
            "claim_type": "source_hint_only",
            "wording": "No generator source claim is allowed because source-eval was run without a source model.",
            "blockers": [blocker],
        },
        "metrics": {
            "top1_accuracy": None,
            "top3_accuracy": None,
            "macro_f1": None,
            "classified_rate": 0.0,
            "open_set_false_attribution_rate": 0.0,
        },
        "per_source": {},
        "confusion": {},
        "items": [],
        "limitations": [
            "source-eval requires a trained source attribution model before any generator can be named.",
            "This artifact is fail-closed and limited to source_hint evidence.",
        ],
    }


def _write_json_payload(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_source_eval_markdown(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_source_eval_markdown(payload), encoding="utf-8")


def _source_eval_markdown(payload: dict[str, object]) -> str:
    policy = object_value(payload.get("source_claim_policy"))
    gate = object_value(payload.get("open_set_gate"))
    metrics = object_value(payload.get("metrics"))
    blockers = object_list(policy.get("blockers")) or object_list(gate.get("blockers")) or object_list(payload.get("blockers"))
    blocker_lines = "\n".join(f"- {blocker}" for blocker in blockers) if blockers else "- none"
    return (
        "# Source Attribution Evaluation\n\n"
        f"- Status: {payload.get('status', 'evaluated')}\n"
        f"- Available: {payload.get('available', True)}\n"
        f"- Samples: {payload.get('samples', 0)}\n"
        f"- Claim ceiling: {policy.get('claim_ceiling', 'source_hint')}\n"
        f"- Source attribution allowed: {policy.get('allowed', False)}\n"
        f"- Open-set gate passed: {gate.get('passed', False)}\n"
        f"- Top-1 accuracy: {metrics.get('top1_accuracy')}\n"
        f"- Macro F1: {metrics.get('macro_f1')}\n\n"
        "## Blockers\n\n"
        f"{blocker_lines}\n"
    )
