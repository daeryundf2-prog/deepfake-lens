from __future__ import annotations

import argparse
from collections.abc import Mapping

from .cli_shared import *
from .cli_value_parsers import _parse_csv

def dispatch_benchmark_commands(args: argparse.Namespace, parsers: Mapping[str, argparse.ArgumentParser]) -> int | None:
    benchmark_parser = parsers["benchmark"]
    if args.command == "benchmark":
        if not 0.0 <= args.target_fpr <= 1.0:
            benchmark_parser.error("--target-fpr must be between 0 and 1")
        validation = None
        benchmark_manifest_path = args.manifest
        auto_discovered_manifest = False
        if args.validate_manifest:
            if benchmark_manifest_path is None:
                benchmark_manifest_path = args.json_out.with_name(f"{args.json_out.stem}.auto-manifest.json")
                write_manifest(args.folder, benchmark_manifest_path, include_fingerprints=True)
                auto_discovered_manifest = True
            validation = validate_split_manifest(benchmark_manifest_path, root=args.folder)
            if auto_discovered_manifest:
                validation["manifest_source"] = "auto_discovered_from_benchmark_folder"
                validation["fail_closed"] = True
                validation["valid"] = False
                validation["status"] = "fail"
                validation["claim_ceiling"] = "not-claimable"
                raw_blocker_codes = validation.get("blocker_codes")
                blocker_codes = {str(code) for code in raw_blocker_codes if isinstance(code, str)} if isinstance(raw_blocker_codes, list) else set()
                blocker_codes.update({"missing_media_type", "missing_license", "missing_citation_url"})
                validation["blocker_codes"] = sorted(blocker_codes)
            if args.manifest_validation_out:
                args.manifest_validation_out.parent.mkdir(parents=True, exist_ok=True)
                args.manifest_validation_out.write_text(json.dumps(validation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            if not validation["valid"] and not auto_discovered_manifest:
                print(
                    json.dumps(
                        {
                            "out": str(args.json_out),
                            "valid": validation["valid"],
                            "blocker_codes": validation["blocker_codes"],
                            "manifest_validation_out": str(args.manifest_validation_out) if args.manifest_validation_out else None,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return 1
        pixel_modes = _parse_csv(args.pixel_modes)
        fusion_profile = load_fusion_profile(args.fusion_profile)
        payload = run_benchmark(
            args.folder,
            pixel_modes=pixel_modes,
            model_paths=[None, *args.model_path],
            manifest_path=benchmark_manifest_path,
            calibration_path=args.calibration,
            fusion_profile=fusion_profile,
            robustness=args.robustness,
            localization=args.localization,
            max_files=args.max_files,
            auto_threshold=args.auto_threshold,
            target_false_positive_rate=args.target_fpr,
            split=args.split,
        )
        if validation is not None:
            payload = attach_manifest_validation(payload, validation)
        write_benchmark(args.json_out, payload)
        if args.md_out:
            write_benchmark_markdown(args.md_out, payload)
        if args.html_out:
            write_benchmark_html(args.html_out, payload)
        print(json.dumps({"out": str(args.json_out), "rows": len(object_list(payload.get("rows"))), "best": payload["best"]}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "benchmark-suite":
        payload = run_benchmark_suite(
            args.folders,
            pixel_modes=_parse_csv(args.pixel_modes),
            model_paths=[None, *args.model_path],
            fusion_profile=load_fusion_profile(args.fusion_profile),
            robustness=args.robustness,
            localization=args.localization,
            max_files=args.max_files,
        )
        write_benchmark_suite(args.out, payload)
        print(json.dumps({"out": str(args.out), "datasets": payload["dataset_count"], "rows": len(object_list(payload.get("rows")))}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "eval-farm":
        payload = write_evaluation_farm_outputs(
            args.config,
            json_out=args.json_out,
            md_out=args.md_out,
            cache_out=args.cache_out,
            previous_path=args.previous,
            tolerance=args.tolerance,
        )
        print(json.dumps({"out": str(args.json_out), "status": payload["status"], "mode": payload["mode"]}, ensure_ascii=False, indent=2))
        return 0 if payload["status"] == "pass" else 1
    if args.command == "fusion":
        payload = calibrate_fusion_profile(
            args.folder,
            pixel_mode=args.pixel,
            model_path=args.model_path,
            manifest_path=args.manifest,
            target_false_positive_rate=args.target_fpr,
            optimize_weights=args.optimize_weights,
            max_files=args.max_files,
        )
        profile_payload = object_value(payload.get("profile"))
        write_json_report(args.out, payload)
        print(json.dumps({"out": str(args.out), "threshold": profile_payload.get("threshold", 67), "metrics": payload["metrics"]}, ensure_ascii=False, indent=2))
        return 0
    return None
