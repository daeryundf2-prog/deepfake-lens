from __future__ import annotations

import argparse
from collections.abc import Mapping

from .cli_shared import *
from .cli_output import _print_ai_source_attribution_methods, _print_ai_source_profiles, _print_dataset_sources

def dispatch_data_catalog_commands(args: argparse.Namespace, parsers: Mapping[str, argparse.ArgumentParser]) -> int | None:
    content_provenance_parser = parsers["content-provenance"]
    datasets_parser = parsers["datasets"]
    if args.command in {"datasets", "dataset-sources"}:
        filters = {"modality": args.modality, "priority": args.priority, "query": args.query}
        payload = list_dataset_sources(**filters)
        if args.json_out:
            write_dataset_sources_json(args.json_out, **filters)
        if args.md_out:
            write_dataset_sources_markdown(args.md_out, **filters)
        if args.verify_timeout <= 0:
            datasets_parser.error("--verify-timeout must be greater than zero")
        if args.verify_limit is not None and args.verify_limit < 1:
            datasets_parser.error("--verify-limit must be at least 1")
        if args.ntire_samples_per_cell < 1:
            datasets_parser.error("--ntire-samples-per-cell must be at least 1")
        if args.verify or args.verify_out:
            source_keys = {str(row.get("key", "")) for row in object_rows(payload.get("sources"))}
            verification_sources = tuple(source for source in DATASET_SOURCES if source.key in source_keys)
            verification = (
                write_dataset_source_verification(args.verify_out, sources=verification_sources, root=Path.cwd(), timeout_seconds=args.verify_timeout, limit=args.verify_limit)
                if args.verify_out
                else verify_dataset_sources(sources=verification_sources, root=Path.cwd(), timeout_seconds=args.verify_timeout, limit=args.verify_limit)
            )
            payload["verification"] = verification
        if args.acquisition_plan_out or args.acquisition_md_out:
            acquisition_kwargs = {
                **filters,
                "data_root": args.data_root,
                "artifact_root": args.artifact_root,
            }
            acquisition_plan = None
            if args.acquisition_plan_out:
                acquisition_plan = write_dataset_acquisition_plan(args.acquisition_plan_out, **acquisition_kwargs)
            if args.acquisition_md_out:
                acquisition_plan = write_dataset_acquisition_plan_markdown(args.acquisition_md_out, **acquisition_kwargs)
            payload["acquisition_plan"] = acquisition_plan
        if args.benchmark_scaffold_out or args.support_matrix_md_out:
            scaffold_kwargs = {
                **filters,
                "data_root": args.data_root,
                "artifact_root": args.artifact_root,
            }
            scaffold = None
            if args.benchmark_scaffold_out:
                scaffold = write_benchmark_scaffold(args.benchmark_scaffold_out, **scaffold_kwargs)
            if args.support_matrix_md_out:
                scaffold = write_benchmark_support_matrix_markdown(args.support_matrix_md_out, **scaffold_kwargs)
            payload["benchmark_scaffold"] = scaffold
        if args.commercial_matrix_out:
            payload["commercial_dataset_matrix"] = write_commercial_dataset_matrix(
                args.commercial_matrix_out,
                data_root=args.data_root,
                artifact_root=args.artifact_root,
            )
        if args.ntire_matrix_out or args.ntire_matrix_md_out:
            ntire_kwargs = {
                "data_root": args.data_root,
                "artifact_root": args.artifact_root,
                "samples_per_cell": args.ntire_samples_per_cell,
            }
            ntire_matrix = None
            if args.ntire_matrix_out:
                ntire_matrix = write_ntire_transform_matrix(args.ntire_matrix_out, **ntire_kwargs)
            if args.ntire_matrix_md_out:
                ntire_matrix = write_ntire_transform_matrix_markdown(args.ntire_matrix_md_out, **ntire_kwargs)
            payload["ntire_transform_matrix"] = ntire_matrix
        if args.format == "json":
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            _print_dataset_sources(payload)
        return 0
    if args.command == "ai-sources":
        if args.methods:
            payload = list_ai_source_attribution_methods(query=args.query, media=args.media)
            if args.json_out:
                write_ai_source_attribution_methods_json(args.json_out, query=args.query, media=args.media)
            if args.md_out:
                write_ai_source_attribution_methods_markdown(args.md_out, query=args.query, media=args.media)
        else:
            payload = list_ai_source_profiles(query=args.query, media=args.media)
            if args.json_out:
                write_ai_source_profiles_json(args.json_out, query=args.query, media=args.media)
            if args.md_out:
                write_ai_source_profiles_markdown(args.md_out, query=args.query, media=args.media)
        if args.format == "json":
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        elif args.methods:
            _print_ai_source_attribution_methods(payload)
        else:
            _print_ai_source_profiles(payload)
        return 0
    if args.command == "content-provenance":
        if args.metadata_bytes < 1:
            content_provenance_parser.error("--metadata-bytes must be at least 1")
        if args.verifier_timeout_seconds <= 0:
            content_provenance_parser.error("--verifier-timeout-seconds must be greater than zero")
        payload = build_content_provenance_report(
            args.folder,
            recursive=not args.no_recursive,
            metadata_bytes=args.metadata_bytes,
            use_official_verifiers=args.official_verifiers,
            c2pa_tool=args.c2patool,
            watermark_command=args.watermark_command,
            verifier_timeout_seconds=args.verifier_timeout_seconds,
        )
        write_content_provenance_report(args.out, payload)
        print(json.dumps({"out": str(args.out), **object_value(payload.get("summary"))}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "red-team":
        payload = write_red_team_suite(args.out, args.folder, manifest_path=args.manifest)
        if args.md_out:
            write_red_team_suite_markdown(args.md_out, payload)
        print(json.dumps({"out": str(args.out), "scenarios": payload["scenario_count"]}, ensure_ascii=False, indent=2))
        return 0
    return None
