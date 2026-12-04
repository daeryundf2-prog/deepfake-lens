#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from deepfake_lens.evaluate import evaluate_image_detector_l4_gate
from deepfake_lens.calibration import binary_metrics, score_distribution


def evaluate_detector_on_holdout(
    manifest_path: Path,
    *,
    detector_name: str = "",
    scores: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    records = manifest.get("records", [])
    if not records or scores is None:
        return {
            "detector": detector_name,
            "status": "no_data",
            "positive_count": 0,
            "negative_count": 0,
        }
    score_pairs: list[tuple[int, bool]] = []
    for record, score_entry in zip(records, scores):
        label = str(record.get("label", "real"))
        is_positive = label in {"ai", "fake", "spoof", "deepfake", "edited"}
        score = int(score_entry.get("score", 0))
        score_pairs.append((score, is_positive))
    positive_count = sum(1 for _, p in score_pairs if p)
    negative_count = sum(1 for _, p in score_pairs if not p)
    metrics = binary_metrics(score_pairs, 67)
    dist = score_distribution(score_pairs)
    eval_payload = {
        "positive_count": positive_count,
        "negative_count": negative_count,
        "metrics": metrics,
        "score_distribution": dist,
    }
    gate = evaluate_image_detector_l4_gate(eval_payload, candidate_key=detector_name)
    return gate


def evaluate_from_eval_json(
    eval_json_path: Path,
    *,
    detector_name: str = "",
) -> dict[str, object]:
    payload = json.loads(eval_json_path.read_text(encoding="utf-8"))
    return evaluate_image_detector_l4_gate(payload, candidate_key=detector_name or str(eval_json_path.stem))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate detector against L4 claim gate from an eval JSON.")
    parser.add_argument("eval_json", type=Path, help="path to eval output JSON (from `deepfake_lens eval`)")
    parser.add_argument("--detector-name", default="", help="detector name for the report")
    parser.add_argument("--out", type=Path, help="output gate evaluation JSON path")
    args = parser.parse_args(argv)
    if not args.eval_json.is_file():
        print(f"error: eval JSON not found: {args.eval_json}", file=sys.stderr)
        return 2
    gate = evaluate_from_eval_json(args.eval_json, detector_name=args.detector_name)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(gate, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(gate, ensure_ascii=False, indent=2))
    status = gate.get("claim_level", "sample-only")
    return 0 if "review-required" in str(status) else 0


if __name__ == "__main__":
    raise SystemExit(main())
