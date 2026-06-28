from __future__ import annotations

import argparse
from collections.abc import Mapping

from .cli_shared import *
from .cli_report_artifacts import _write_claim_artifact_bundle

def dispatch_data_quality_commands(args: argparse.Namespace, parsers: Mapping[str, argparse.ArgumentParser]) -> int | None:
    claim_policy_parser = parsers["claim-policy"]
    hard_examples_parser = parsers["hard-examples"]
    hard_regression_parser = parsers["hard-regression"]
    if args.command == "hard-examples":
        if not args.eval and not args.source_eval:
            hard_examples_parser.error("--eval or --source-eval is required")
        if args.max_cases < 1:
            hard_examples_parser.error("--max-cases must be at least 1")
        payload = write_hard_example_report(
            args.out,
            eval_path=args.eval,
            source_eval_path=args.source_eval,
            current_eval_path=args.current_eval,
            current_source_eval_path=args.current_source_eval,
            train_manifest_path=args.train_manifest,
            calibration_manifest_path=args.calibration_manifest,
            heldout_manifest_path=args.heldout_manifest,
            max_cases=args.max_cases,
            public_pack=args.public_pack,
            label_source=args.label_source,
            license_name=args.license_name,
            source_permission=args.source_permission,
            media_type=args.media_type,
            detector_profile=args.detector_profile,
        )
        hard_manifest = hard_example_mapping(payload.get("hard_example_manifest"))
        summary = hard_example_mapping(payload.get("summary"))
        public_pack = hard_example_mapping(payload.get("public_pack"))
        release_gate = hard_example_mapping(payload.get("release_gate"))
        if args.manifest_out:
            args.manifest_out.parent.mkdir(parents=True, exist_ok=True)
            args.manifest_out.write_text(json.dumps(hard_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if args.md_out:
            write_hard_example_markdown(args.md_out, payload)
        print(json.dumps({"out": str(args.out), **summary}, ensure_ascii=False, indent=2))
        if public_pack.get("status") == "rejected" or release_gate.get("status") == "blocked":
            return 2
        return 0
    if args.command == "hard-regression":
        if args.max_cases < 1:
            hard_regression_parser.error("--max-cases must be at least 1")
        payload = write_hard_regression_report(
            args.out,
            eval_paths=args.eval_paths,
            source_eval_paths=args.source_eval_paths,
            current_eval_path=args.current_eval,
            current_source_eval_path=args.current_source_eval,
            train_manifest_path=args.train_manifest,
            calibration_manifest_path=args.calibration_manifest,
            heldout_manifest_path=args.heldout_manifest,
            final_root=args.final_root,
            max_cases=args.max_cases,
            public_pack=args.public_pack,
            label_source=args.label_source,
            license_name=args.license_name,
            source_permission=args.source_permission,
            media_type=args.media_type,
            detector_profile=args.detector_profile,
        )
        hard_manifest = hard_example_mapping(payload.get("hard_example_manifest"))
        summary = hard_example_mapping(payload.get("summary"))
        release_gate = hard_example_mapping(payload.get("release_gate"))
        if args.manifest_out:
            args.manifest_out.parent.mkdir(parents=True, exist_ok=True)
            args.manifest_out.write_text(json.dumps(hard_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if args.md_out:
            write_hard_regression_markdown(args.md_out, payload)
        print(json.dumps({"out": str(args.out), **summary}, ensure_ascii=False, indent=2))
        return 2 if args.strict and release_gate.get("status") == "blocked" else 0
    if args.command == "claim-policy":
        if not any([args.scan_json, args.eval_json, args.holdout_report, args.source_eval, args.model_card, args.benchmark]):
            claim_policy_parser.error("at least one evidence artifact is required")
        payload = write_claim_policy_report(
            args.out,
            scan_path=args.scan_json,
            eval_path=args.eval_json,
            holdout_report_path=args.holdout_report,
            source_eval_path=args.source_eval,
            model_card_path=args.model_card,
            benchmark_path=args.benchmark,
        )
        if args.md_out:
            write_claim_policy_markdown(args.md_out, payload)
        if args.claim_strength_out:
            write_json_report(args.claim_strength_out, object_value(payload.get("claim_strength")))
        claim_strength = object_value(payload.get("claim_strength"))
        if args.claim_artifact_dir:
            _write_claim_artifact_bundle(
                args.claim_artifact_dir,
                {
                    "scan.json": args.scan_json,
                    "eval.json": args.eval_json,
                    "holdout-report.json": args.holdout_report,
                    "source-eval.json": args.source_eval,
                    "model-card.json": args.model_card,
                    "benchmark.json": args.benchmark,
                    "claim-policy.json": args.out,
                    "claim-strength.json": args.claim_strength_out,
                    "claim-policy.md": args.md_out,
                },
            )
        print(
            json.dumps(
                {
                    "out": str(args.out),
                    "max_allowed_level": payload["max_allowed_level"],
                    "claim_level": payload.get("claim_level", payload.get("max_allowed_level", "none")),
                    "claim_strength": claim_strength.get("level", "L0"),
                    "evidence_basis": payload.get("evidence_basis", {}),
                    "limitations": payload.get("limitations", []),
                    "recommended_wording": payload.get("recommended_wording", ""),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.command == "repro-package":
        payload = write_reproducibility_package(
            args.out,
            command=args.recorded_command,
            inputs=args.input,
            artifacts=args.artifact,
            run_id=args.run_id,
        )
        if args.md_out:
            write_reproducibility_markdown(args.md_out, payload)
        hashes = object_value(payload.get("hashes"))
        print(json.dumps({"out": str(args.out), "run_id": payload["run_id"], "config_hash": hashes.get("config_hash", "")}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "dataset-validate":
        payload = write_split_manifest_validation(args.manifest, args.out, root=args.root)
        print(
            json.dumps(
                {
                    "out": str(args.out),
                    "status": payload["status"],
                    "valid": payload["valid"],
                    "blocker_codes": payload["blocker_codes"],
                    "claim_ceiling": payload["claim_ceiling"],
                    "record_count": payload["record_count"],
                    "split_leakage_status": payload["split_leakage_status"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if payload["valid"] else 1
    return None
