from __future__ import annotations

import argparse
from collections.abc import Mapping

from .cli_shared import *
from .cli_report_artifacts import _write_claim_artifact_bundle
from .cli_source_eval_output import _source_eval_missing_model_payload, _write_json_payload, _write_source_eval_markdown

def dispatch_training_commands(args: argparse.Namespace, parsers: Mapping[str, argparse.ArgumentParser]) -> int | None:
    calibrate_parser = parsers["calibrate"]
    source_robustness_parser = parsers["source-robustness"]
    source_train_parser = parsers["source-train"]
    train_detector_parser = parsers["train-detector"]
    if args.command == "calibrate":
        if not 0.0 <= args.target_fpr <= 1.0:
            calibrate_parser.error("--target-fpr must be between 0 and 1")
        if args.eval_split and not args.split:
            calibrate_parser.error("--eval-split requires --split so calibration and test data are explicit")
        split_filter = [item.strip().lower() for item in str(args.split or "").split(",") if item.strip()]
        if any(item in {"hidden-final", "evaluation-only"} for item in split_filter):
            calibrate_parser.error("hidden-final data is report-only and cannot tune thresholds")
        payload = calibrate_dataset(
            args.folder,
            pixel_mode=args.pixel,
            pixel_max_side=args.pixel_max_side,
            target_false_positive_rate=args.target_fpr,
            max_files=args.max_files,
            model_path=args.model_path,
            manifest_path=args.manifest,
            split=args.split,
        )
        write_json_report(args.out, payload)
        claim_bundle_artifacts: dict[str, Path | None] = {"calibration.json": args.out}
        if args.eval_split:
            default_eval_out = args.claim_artifact_dir / "holdout-eval.json" if args.claim_artifact_dir else None
            default_holdout_report_out = args.claim_artifact_dir / "holdout-report.json" if args.claim_artifact_dir else None
            eval_payload = evaluate_dataset(
                args.folder,
                pixel_mode=args.pixel,
                pixel_max_side=args.pixel_max_side,
                model_path=args.model_path,
                manifest_path=args.manifest,
                max_files=args.max_files,
                split=args.eval_split,
                threshold_override=int_value(payload.get("threshold"), default=67),
                threshold_source_override="holdout_calibration",
                calibration_target_false_positive_rate=args.target_fpr,
            )
            eval_out = args.eval_out or default_eval_out
            if eval_out:
                write_json_report(eval_out, eval_payload)
                claim_bundle_artifacts["holdout-eval.json"] = eval_out
            holdout_report_out = args.holdout_report_out or default_holdout_report_out
            if holdout_report_out:
                holdout_report = build_holdout_calibration_report(
                    args.folder,
                    pixel_mode=args.pixel,
                    pixel_max_side=args.pixel_max_side,
                    target_false_positive_rate=args.target_fpr,
                    model_path=args.model_path,
                    manifest_path=args.manifest,
                    max_files=args.max_files,
                    calibration_split=args.split or "val",
                    test_split=args.eval_split,
                )
                write_json_report(holdout_report_out, holdout_report)
                claim_bundle_artifacts["holdout-report.json"] = holdout_report_out
        if args.claim_artifact_dir:
            _write_claim_artifact_bundle(args.claim_artifact_dir, claim_bundle_artifacts)
        if args.report_out:
            report = build_calibration_report(
                args.folder,
                pixel_mode=args.pixel,
                pixel_max_side=args.pixel_max_side,
                target_false_positive_rate=args.target_fpr,
                model_path=args.model_path,
                manifest_path=args.manifest,
                max_files=args.max_files,
                split=args.split,
            )
            write_calibration_report(args.report_out, report)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if args.command == "train":
        payload = train_portable_baseline(
            args.folder,
            pixel_mode=args.pixel,
            pixel_max_side=args.pixel_max_side,
            target_false_positive_rate=args.target_fpr,
            max_files=args.max_files,
            manifest_path=args.manifest,
            split=args.split,
        )
        write_json_report(args.out, payload)
        print(json.dumps({"out": str(args.out), "threshold": payload["threshold"], "metrics": payload.get("metrics", {})}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "train-detector":
        if args.max_side < 16:
            train_detector_parser.error("--max-side must be at least 16")
        if args.min_class_count < 1:
            train_detector_parser.error("--min-class-count must be at least 1")
        if not 0.0 <= args.target_fpr <= 1.0:
            train_detector_parser.error("--target-fpr must be between 0 and 1")
        payload = write_pixel_detector_model(
            args.folder,
            args.out,
            manifest_path=args.manifest,
            max_side=args.max_side,
            min_class_count=args.min_class_count,
            target_false_positive_rate=args.target_fpr,
            split=args.split,
        )
        eval_payload = None
        if args.eval_split:
            eval_payload = evaluate_dataset(
                args.folder,
                pixel_mode=args.eval_pixel,
                model_path=args.out,
                manifest_path=args.manifest,
                split=args.eval_split,
            )
            if args.eval_out:
                write_json_report(args.eval_out, eval_payload)
        print(
            json.dumps(
                {
                    "out": str(args.out),
                    "ready": payload.get("ready"),
                    "ready_blockers": payload.get("ready_blockers", []),
                    "threshold": payload.get("threshold"),
                    "class_counts": payload.get("class_counts", {}),
                    "eval_metrics": eval_payload.get("metrics", {}) if isinstance(eval_payload, dict) else {},
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.command == "source-train":
        if args.max_side < 16:
            source_train_parser.error("--max-side must be at least 16")
        if args.min_class_count < 1:
            source_train_parser.error("--min-class-count must be at least 1")
        payload = write_source_attribution_model(
            args.folder,
            args.out,
            manifest_path=args.manifest,
            max_side=args.max_side,
            min_class_count=args.min_class_count,
            split=args.split,
        )
        print(
            json.dumps(
                {
                    "out": str(args.out),
                    "ready": payload.get("ready"),
                    "ready_blockers": payload.get("ready_blockers", []),
                    "class_count": payload.get("class_count"),
                    "training_scope": payload.get("training_scope", {}),
                    "image_source_label_counts": payload.get("image_source_label_counts", {}),
                    "calibration": payload.get("calibration", {}),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.command == "source-eval":
        if args.model:
            payload = (
                write_source_attribution_eval(
                    args.folder,
                    args.model,
                    args.out,
                    manifest_path=args.manifest,
                    holdout_manifest_path=args.holdout_manifest,
                    split=args.split,
                )
                if args.out
                else evaluate_source_attribution_model(
                    args.folder,
                    args.model,
                    manifest_path=args.manifest,
                    holdout_manifest_path=args.holdout_manifest,
                    split=args.split,
                )
            )
        else:
            payload = _source_eval_missing_model_payload(args.folder, manifest_path=args.manifest, holdout_manifest_path=args.holdout_manifest, split=args.split)
            if args.out:
                _write_json_payload(args.out, payload)
        if args.md_out:
            _write_source_eval_markdown(args.md_out, payload)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if args.command == "source-robustness":
        payload = {}
        if args.plan_out:
            payload["plan"] = write_source_robustness_plan(
                args.plan_out,
                args.folder,
                manifest_path=args.manifest,
                split=args.split,
            )
        if args.model:
            payload["evaluation"] = (
                write_source_robustness_eval(
                    args.out,
                    args.folder,
                    args.model,
                    manifest_path=args.manifest,
                    split=args.split,
                )
                if args.out
                else evaluate_source_robustness_model(args.folder, args.model, manifest_path=args.manifest, split=args.split)
            )
        if not payload:
            source_robustness_parser.error("--plan-out or --model is required")
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    return None
