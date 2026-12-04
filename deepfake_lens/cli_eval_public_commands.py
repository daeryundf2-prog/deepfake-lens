from __future__ import annotations

import argparse
from collections.abc import Mapping

from .cli_shared import *
from .cli_report_artifacts import _write_claim_artifact_bundle

def dispatch_eval_public_commands(args: argparse.Namespace, parsers: Mapping[str, argparse.ArgumentParser]) -> int | None:
    eval_parser = parsers["eval"]
    failure_loop_parser = parsers["failure-loop"]
    model_improve_parser = parsers["model-improve"]
    public_benchmark_farm_parser = parsers["public-benchmark-farm"]
    public_smoke_parser = parsers["public-smoke-report"]
    if args.command == "eval":
        if not 0.0 <= args.target_fpr <= 1.0:
            eval_parser.error("--target-fpr must be between 0 and 1")
        fusion_profile = load_fusion_profile(args.fusion_profile)
        evaluator = evaluate_robustness_dataset if args.robustness else evaluate_dataset
        payload = evaluator(
            args.folder,
            pixel_mode=args.pixel,
            pixel_max_side=args.pixel_max_side,
            calibration_path=args.calibration,
            model_path=args.model_path,
            manifest_path=args.manifest,
            fusion_profile=fusion_profile,
            localization=args.localization,
            heatmap_dir=args.heatmap_dir,
            max_files=args.max_files,
            calibration_target_false_positive_rate=args.target_fpr,
            auto_threshold=args.auto_threshold,
            split=args.split,
        )
        if args.json_out:
            write_json_report(args.json_out, payload)
        if args.claim_artifact_dir:
            eval_out = args.json_out or args.claim_artifact_dir / "eval.json"
            if not args.json_out:
                write_json_report(eval_out, payload)
            _write_claim_artifact_bundle(args.claim_artifact_dir, {"eval.json": eval_out})
        if args.calibration_out:
            recommended_calibration = payload.get("recommended_calibration")
            calibration_payload: dict[str, object] = dict(recommended_calibration) if isinstance(recommended_calibration, dict) else {}
            calibration_payload["applied_to_evaluation"] = bool(args.auto_threshold)
            calibration_payload["metrics_at_recommended_threshold"] = payload.get("metrics_at_recommended_threshold", {})
            calibration_payload["score_distribution"] = payload.get("score_distribution", {})
            calibration_payload["threshold_operating_points"] = payload.get("threshold_operating_points", [])
            calibration_payload["calibration_readiness"] = payload.get("calibration_readiness", {})
            calibration_payload.setdefault("calibration_contract", {})
            calibration_payload.setdefault("calibration_status", {})
            write_json_report(args.calibration_out, calibration_payload)
        if args.html_out:
            write_eval_html_report(args.html_out, payload, redact_paths=args.redact_paths)
        if args.case_html_out:
            write_case_review_html(args.case_html_out, payload, redact_paths=args.redact_paths)
        if args.case_review_jsonl_out:
            write_case_review_jsonl(args.case_review_jsonl_out, payload)
        if args.overlay_html_out:
            write_heatmap_overlay_html(args.overlay_html_out, payload, redact_paths=args.redact_paths)
        if args.localization_benchmark_out:
            write_localization_benchmark(args.localization_benchmark_out, payload)
        patch_manifest = None
        if args.patch_manifest_out:
            patch_manifest = write_patch_manifest(
                args.patch_manifest_out,
                payload,
                min_tile_score=args.patch_min_score,
                top_k_per_image=args.patch_top_k,
            )
        if args.patch_html_out:
            patch_manifest = patch_manifest or build_patch_manifest(
                payload,
                min_tile_score=args.patch_min_score,
                top_k_per_image=args.patch_top_k,
            )
            write_patch_manifest_html(args.patch_html_out, patch_manifest, redact_paths=args.redact_paths)
        cases = object_value(payload.get("case_summary"))
        if args.false_positive_out:
            rows = object_rows(cases.get("false_positives"))
            write_cases_jsonl(args.false_positive_out, rows)
        if args.false_negative_out:
            rows = object_rows(cases.get("false_negatives"))
            write_cases_jsonl(args.false_negative_out, rows)
        if getattr(args, "l4_gate", False):
            from .evaluate import evaluate_image_detector_l4_gate

            l4_payload = evaluate_image_detector_l4_gate(payload, candidate_key=str(getattr(args, "model_path", "") or ""))
            if args.l4_gate_out:
                write_json_report(args.l4_gate_out, l4_payload)
            print(json.dumps(l4_payload, ensure_ascii=False, indent=2))
            return 0
        print(json.dumps(payload["metrics"], ensure_ascii=False, indent=2))
        return 0
    if args.command == "public-smoke-report":
        if args.threshold is not None and not (0 <= args.threshold <= 100):
            public_smoke_parser.error("--threshold must be between 0 and 100")
        try:
            payload = write_public_smoke_report(args.out, args.eval, threshold=args.threshold)
        except ValueError as exc:
            public_smoke_parser.error(str(exc))
        if args.md_out:
            write_public_smoke_markdown(args.md_out, payload)
        print(json.dumps({"out": str(args.out), **object_value(payload.get("summary"))}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "public-benchmark-farm":
        if args.max_attempts < 1:
            public_benchmark_farm_parser.error("--max-attempts must be at least 1")
        evidence_root = args.evidence_root if args.evidence_root is not None else args.out.parent
        payload = write_public_benchmark_farm(
            args.out,
            args.failures_md_out,
            evidence_root=evidence_root,
            local_data_root=args.local_data_root,
            max_attempts=args.max_attempts,
        )
        print(
            json.dumps(
                {
                    "out": str(args.out),
                    "failures_md_out": str(args.failures_md_out),
                    "validation_attempts": len(object_list(payload.get("validation_matrix"))),
                    "failure_records": len(object_list(payload.get("failure_records"))),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.command == "failure-loop":
        eval_paths = [*args.eval, *args.eval_paths]
        if not eval_paths:
            failure_loop_parser.error("--eval is required")
        if args.max_cases < 1:
            failure_loop_parser.error("--max-cases must be at least 1")
        try:
            payload = build_failure_retest_report(
                eval_paths,
                scan_paths=args.scan,
                artifact_root=args.artifact_root,
                max_cases=args.max_cases,
            )
        except ValueError as exc:
            failure_loop_parser.error(str(exc))
        write_failure_retest_report(args.out, payload)
        if args.md_out:
            write_failure_retest_markdown(args.md_out, payload)
        hard_example_manifest = None
        if args.hard_example_manifest_out:
            hard_example_manifest = write_failure_hard_example_manifest(args.hard_example_manifest_out, payload)
        aggregate = object_value(payload.get("aggregate"))
        output_summary = {"out": str(args.out), **aggregate}
        if hard_example_manifest is not None:
            output_summary["hard_example_manifest_out"] = str(args.hard_example_manifest_out)
            output_summary["hard_example_manifest_status"] = str(hard_example_manifest.get("status", ""))
        print(json.dumps(output_summary, ensure_ascii=False, indent=2))
        if args.strict_hard_examples and hard_example_manifest is not None and hard_example_manifest.get("status") == "blocked":
            return 2
        return 0
    if args.command == "model-improve":
        try:
            payload = write_model_improvement_plan(
                args.out,
                public_smoke_path=args.public_smoke,
                eval_path=args.eval,
                source_eval_path=args.source_eval,
                benchmark_path=args.benchmark,
                artifact_root=args.artifact_root,
            )
        except ValueError as exc:
            model_improve_parser.error(str(exc))
        if args.md_out:
            write_model_improvement_markdown(args.md_out, payload)
        baseline = object_value(payload.get("current_baseline"))
        top_candidate = first_object(object_list(payload.get("priority_order")))
        print(
            json.dumps(
                {
                    "out": str(args.out),
                    "md_out": str(args.md_out) if args.md_out else "",
                    "missed_generators": baseline.get("missed_generators", []),
                    "top_candidate": top_candidate.get("key", ""),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.command == "localization-patches":
        payload = json.loads(args.eval_json.read_text(encoding="utf-8"))
        patch_manifest = write_patch_manifest(
            args.out,
            payload,
            min_tile_score=args.min_tile_score,
            top_k_per_image=args.top_k_per_image,
        )
        if args.html_out:
            write_patch_manifest_html(args.html_out, patch_manifest, redact_paths=args.redact_paths)
        patch_summary = object_value(patch_manifest.get("summary"))
        print(json.dumps({"out": str(args.out), "patches": patch_summary.get("patches", 0)}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "review":
        payload = build_review_feedback(args.review_jsonl, root=args.root)
        write_review_feedback(args.out, payload)
        if args.manifest_out:
            write_review_manifest(args.manifest_out, build_review_manifest(args.review_jsonl, root=args.root, split=args.split))
        if args.csv_out:
            write_review_csv(args.csv_out, payload)
        if args.html_out:
            write_review_html(args.html_out, payload, redact_paths=args.redact_paths)
        summary = object_value(payload.get("summary"))
        print(json.dumps({"out": str(args.out), **summary}, ensure_ascii=False, indent=2))
        return 0
    return None
