from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from deepfake_lens.json_types import object_value


def run_claim_strength_check(scope: str) -> dict[str, object] | None:
    if scope not in {"deepfake", "all"}:
        return None
    print("\n==> claim_strength_policy")
    failures: list[str] = []
    try:
        from deepfake_lens.claims import build_claim_policy_report, has_affirmative_certainty_language

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan = root / "scan.json"
            scan.write_text(
                json.dumps({"items": [{"result": {"score": 88, "ai_score": 88, "content_class": "ai_generated"}}]}, ensure_ascii=False),
                encoding="utf-8",
            )
            payload = build_claim_policy_report(scan_path=scan)
            if object_value(payload.get("claim_strength")).get("level") != "L2":
                failures.append("scan-only AI evidence should be capped at L2")
            eval_json = _write_eval_json(root)
            eval_only = build_claim_policy_report(scan_path=scan, eval_path=eval_json)
            if object_value(eval_only.get("claim_strength")).get("level") != "L2":
                failures.append("eval-only evidence should not self-promote to L3")
            holdout_report = _write_holdout_report(root)
            holdout = build_claim_policy_report(scan_path=scan, holdout_report_path=holdout_report)
            if object_value(holdout.get("claim_strength")).get("level") != "L3":
                failures.append("holdout-report evidence should support L3 when metric gates pass")
            if has_affirmative_certainty_language("이 보고서는 로컬 triage 결과이며 법적 확정 판정이 아닙니다."):
                failures.append("negative legal certainty disclaimer should be allowed")
            if not has_affirmative_certainty_language("증거상 조작이 확정입니다."):
                failures.append("affirmative certainty language should be blocked")
    except (ImportError, OSError, TypeError, ValueError, KeyError) as exc:
        failures.append(str(exc))
    for failure in failures:
        print(f"ERROR: {failure}", file=sys.stderr)
    return {"id": "claim_strength_policy", "returncode": 1 if failures else 0, "failures": failures}


def _write_eval_json(root: Path) -> Path:
    eval_json = root / "eval.json"
    eval_json.write_text(json.dumps({"threshold": 52, "threshold_source": "holdout_calibration", "split_filter": ["test"], "metrics": _passing_metrics()}, ensure_ascii=False), encoding="utf-8")
    return eval_json


def _write_holdout_report(root: Path) -> Path:
    holdout_report = root / "holdout-report.json"
    holdout_report.write_text(
        json.dumps(
            {
                "version": "holdout-calibration-report-v1",
                "calibration_split": ["val"],
                "test_split": ["test"],
                "test_evaluation": {"threshold": 52, "threshold_source": "holdout_calibration", "metrics": _passing_metrics()},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return holdout_report


def _passing_metrics() -> dict[str, object]:
    return {
        "samples": 200,
        "true_positive": 90,
        "false_positive": 10,
        "true_negative": 90,
        "false_negative": 10,
        "recall": 0.9,
        "false_positive_rate": 0.1,
        "auroc": 0.8,
        "average_precision": 0.8,
    }
