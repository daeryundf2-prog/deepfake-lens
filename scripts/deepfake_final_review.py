#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import cast

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from deepfake_lens.json_types import float_value, object_list, object_rows, object_value
from deepfake_lens.readiness_claim_governance import public_dataset_gate_passed
from scripts.deepfake_final_review_helpers import (
    cannot_claim_text,
    claim_level,
    claimable_text,
    evidence_integrity,
    final_reviewer,
    fresh_benchmark_gate,
    lane_rows,
    metric_delta_summary,
    sub_score,
    unsupported_rows,
)


_JSON_LOADS: Callable[[str], object] = json.loads


def read_json_object(path: Path) -> dict[str, object]:
    payload = _JSON_LOADS(path.read_text(encoding="utf-8"))
    return object_value(payload)


def read_optional_json_object(path: Path | None) -> dict[str, object]:
    if path is None:
        return {}
    return read_json_object(path)


def build_final_review(
    *,
    baseline_readiness: dict[str, object],
    final_readiness: dict[str, object],
    quality_gate: dict[str, object],
    web_smoke: dict[str, object],
    image_benchmark: dict[str, object],
    video_benchmark: dict[str, object],
    audio_benchmark: dict[str, object],
    source_eval: dict[str, object],
    provenance: dict[str, object],
    metric_delta: dict[str, object],
    evaluation_farm: dict[str, object],
    evidence_manifest: dict[str, object],
) -> dict[str, object]:
    baseline_detector = sub_score(baseline_readiness, "detector_performance")
    final_detector = sub_score(final_readiness, "detector_performance")
    baseline_score = float_value(baseline_readiness.get("overall_score"))
    final_score = float_value(final_readiness.get("overall_score"))
    release_gate_blockers = object_rows(final_readiness.get("release_gate_blockers"))
    modality_readiness = object_value(final_readiness.get("modality_readiness"))
    unsupported_lanes = object_rows(final_readiness.get("unsupported_lanes"))
    governance = object_value(final_readiness.get("claim_strength_governance"))
    commercial_contract = object_value(governance.get("commercial_grade_contract"))
    public_gate = object_value(governance.get("required_public_dataset_gate"))
    readiness_contract_allows_score_target = (
        final_readiness.get("score_target_supported") is True
        and bool(commercial_contract.get("global_commercial_grade_allowed"))
        and public_dataset_gate_passed(public_gate)
    )
    score_target_supported = (
        final_score >= 9.5
        and str(final_readiness.get("decision", "")) in {"limited_pilot", "ready"}
        and not release_gate_blockers
        and readiness_contract_allows_score_target
    )
    fresh_gate = fresh_benchmark_gate(evaluation_farm)
    integrity = evidence_integrity(evidence_manifest, metric_delta)
    quality_passed = bool(quality_gate.get("passed"))
    web_smoke_passed = bool(web_smoke.get("passed"))
    return {
        "version": "deepfake-lens-final-evidence-review-v1",
        "baseline_vs_final_metric_deltas": {
            "overall_score_delta": round(final_score - baseline_score, 2),
            "detector_performance_delta": round(final_detector - baseline_detector, 2),
            "baseline_overall_score": baseline_score,
            "final_overall_score": final_score,
            "baseline_detector_performance": baseline_detector,
            "final_detector_performance": final_detector,
        },
        "claim_level_before_after": {
            "before": claim_level(baseline_readiness),
            "after": claim_level(final_readiness),
            "final_decision": str(final_readiness.get("decision", "blocked")),
        },
        "lanes": lane_rows(modality_readiness, image_benchmark, video_benchmark, audio_benchmark, source_eval, provenance),
        "unsupported_models_datasets": unsupported_rows(unsupported_lanes, release_gate_blockers),
        "false_positive_false_negative_summary": {
            "false_positive_notes": object_rows(final_readiness.get("false_positive_notes")),
            "false_negative_notes": object_rows(final_readiness.get("false_negative_notes")),
        },
        "quality": {
            "quality_gate_passed": quality_passed,
            "web_smoke_passed": web_smoke_passed,
        },
        "metric_delta": metric_delta_summary(metric_delta),
        "fresh_benchmark_gate": fresh_gate,
        "evidence_integrity": integrity,
        "final_reviewer": final_reviewer(
            score_target_supported=score_target_supported,
            quality_passed=quality_passed,
            web_smoke_passed=web_smoke_passed,
            fresh_benchmark_gate=fresh_gate,
            evidence_integrity=integrity,
        ),
        "score_target_supported": score_target_supported,
        "what_can_be_claimed": claimable_text(final_readiness, score_target_supported),
        "what_cannot_be_claimed": cannot_claim_text(score_target_supported),
    }


def render_markdown(review: dict[str, object]) -> str:
    deltas = object_value(review.get("baseline_vs_final_metric_deltas"))
    claims = object_value(review.get("claim_level_before_after"))
    quality = object_value(review.get("quality"))
    lines = [
        "# Deepfake Lens Final Evidence Review",
        "",
        "## Baseline vs Final Metric Deltas",
        f"- Overall score delta: {deltas.get('overall_score_delta', 0)}",
        f"- Detector performance delta: {deltas.get('detector_performance_delta', 0)}",
        f"- Baseline overall score: {deltas.get('baseline_overall_score', 0)}",
        f"- Final overall score: {deltas.get('final_overall_score', 0)}",
        "",
        "## Claim Level Before/After",
        f"- Before: {claims.get('before', '')}",
        f"- After: {claims.get('after', '')}",
        f"- Final decision: {claims.get('final_decision', 'blocked')}",
        "",
        "## Passed/Failed Lanes",
    ]
    for lane in object_rows(review.get("lanes")):
        lane_text = f"- {lane.get('lane', '')}: {lane.get('status', '')}; samples={lane.get('samples', 0)}; evidence={lane.get('evidence', '')}"
        lines.append(lane_text)
    lines.extend(["", "## False Positive And False Negative Summary"])
    fp_notes = object_rows(object_value(review.get("false_positive_false_negative_summary")).get("false_positive_notes"))
    fn_notes = object_rows(object_value(review.get("false_positive_false_negative_summary")).get("false_negative_notes"))
    lines.append(f"- False positive note rows: {len(fp_notes)}")
    lines.append(f"- False negative note rows: {len(fn_notes)}")
    lines.extend(["", "## Known Unsupported Models/Datasets"])
    for row in object_rows(review.get("unsupported_models_datasets")):
        lines.append(f"- {row.get('id', row.get('lane', 'unsupported'))}: {row.get('reason', row.get('blocker', ''))}")
    metric_delta = object_value(review.get("metric_delta"))
    fresh_gate = object_value(review.get("fresh_benchmark_gate"))
    integrity = object_value(review.get("evidence_integrity"))
    reviewer = object_value(review.get("final_reviewer"))
    lines.extend(
        [
            "",
            "## Metric Delta",
            f"- Status: `{metric_delta.get('status', 'missing')}`",
            f"- Improvement kinds: {', '.join(str(item) for item in object_list(metric_delta.get('improvement_kinds'))) or '-'}",
            "",
            "## Fresh Benchmark Gate",
            f"- Status: `{fresh_gate.get('status', 'fail')}`",
            f"- Freshness: `{fresh_gate.get('freshness_gate', 'missing')}`",
            f"- Evaluation-only training allowed: `{fresh_gate.get('evaluation_only_training_allowed', True)}`",
            "",
            "## Evidence Integrity",
            f"- Status: `{integrity.get('status', 'fail')}`",
            f"- Evidence manifest: `{integrity.get('manifest_status', 'missing')}`",
            f"- Metric delta: `{integrity.get('metric_delta_status', 'missing')}`",
            "",
            "## Final Reviewer Decision",
            f"- Evidence approved: `{reviewer.get('evidence_approved', False)}`",
            f"- Claim language approved: `{reviewer.get('claim_language_approved', False)}`",
            f"- Strong readiness approved: `{reviewer.get('strong_readiness_approved', False)}`",
            f"- Decision: {reviewer.get('decision', '')}",
        ]
    )
    lines.extend(
        [
            "",
            "## What Can Be Claimed",
            f"- {review.get('what_can_be_claimed', '')}",
            "",
            "## What Cannot Be Claimed",
        ]
    )
    for item in object_list(review.get("what_cannot_be_claimed")):
        lines.append(f"- {item}")
    lines.extend(
        [
            "",
            "## Verification",
            f"- Quality gate passed: {quality.get('quality_gate_passed', False)}",
            f"- Web smoke passed: {quality.get('web_smoke_passed', False)}",
        ]
    )
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build the final Deepfake Lens evidence review.")
    _ = parser.add_argument("--baseline-readiness", type=Path, required=True)
    _ = parser.add_argument("--final-readiness", type=Path, required=True)
    _ = parser.add_argument("--quality-gate", type=Path, required=True)
    _ = parser.add_argument("--web-smoke", type=Path, required=True)
    _ = parser.add_argument("--image-benchmark", type=Path, required=True)
    _ = parser.add_argument("--video-benchmark", type=Path, required=True)
    _ = parser.add_argument("--audio-benchmark", type=Path, required=True)
    _ = parser.add_argument("--source-eval", type=Path, required=True)
    _ = parser.add_argument("--provenance", type=Path, required=True)
    _ = parser.add_argument("--metric-delta", type=Path)
    _ = parser.add_argument("--evaluation-farm", type=Path)
    _ = parser.add_argument("--evidence-manifest", type=Path)
    _ = parser.add_argument("--out-json", type=Path, required=True)
    _ = parser.add_argument("--out-md", type=Path, required=True)
    return parser


def _arg_path(namespace: argparse.Namespace, name: str) -> Path:
    values = cast(dict[str, object], vars(namespace))
    value = values.get(name)
    if isinstance(value, Path):
        return value
    return Path(str(value))


def _optional_arg_path(namespace: argparse.Namespace, name: str) -> Path | None:
    values = cast(dict[str, object], vars(namespace))
    value = values.get(name)
    if value is None:
        return None
    if isinstance(value, Path):
        return value
    return Path(str(value))


def main() -> int:
    args = build_parser().parse_args()
    out_json = _arg_path(args, "out_json")
    out_md = _arg_path(args, "out_md")
    review = build_final_review(
        baseline_readiness=read_json_object(_arg_path(args, "baseline_readiness")),
        final_readiness=read_json_object(_arg_path(args, "final_readiness")),
        quality_gate=read_json_object(_arg_path(args, "quality_gate")),
        web_smoke=read_json_object(_arg_path(args, "web_smoke")),
        image_benchmark=read_json_object(_arg_path(args, "image_benchmark")),
        video_benchmark=read_json_object(_arg_path(args, "video_benchmark")),
        audio_benchmark=read_json_object(_arg_path(args, "audio_benchmark")),
        source_eval=read_json_object(_arg_path(args, "source_eval")),
        provenance=read_json_object(_arg_path(args, "provenance")),
        metric_delta=read_optional_json_object(_optional_arg_path(args, "metric_delta")),
        evaluation_farm=read_optional_json_object(_optional_arg_path(args, "evaluation_farm")),
        evidence_manifest=read_optional_json_object(_optional_arg_path(args, "evidence_manifest")),
    )
    out_json.parent.mkdir(parents=True, exist_ok=True)
    _ = out_json.write_text(json.dumps(review, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    out_md.parent.mkdir(parents=True, exist_ok=True)
    _ = out_md.write_text(render_markdown(review), encoding="utf-8")
    print(json.dumps({"out": str(out_json), "score_target_supported": review["score_target_supported"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
