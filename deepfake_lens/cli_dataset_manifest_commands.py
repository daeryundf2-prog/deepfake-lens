from __future__ import annotations

import argparse
from collections.abc import Mapping

from .cli_shared import *
from .cli_value_parsers import _parse_csv, _parse_split_ratios

def dispatch_dataset_manifest_commands(args: argparse.Namespace, parsers: Mapping[str, argparse.ArgumentParser]) -> int | None:
    dataset_fetch_parser = parsers["dataset-fetch"]
    dataset_parser = parsers["dataset"]
    if args.command == "dataset-fetch":
        if args.timeout_seconds <= 0:
            dataset_fetch_parser.error("--timeout-seconds must be greater than zero")
        if args.dry_run or args.dry_run_out:
            payload = build_dataset_fetch_dry_run(args.source, out_root=args.out_root, rows=args.rows)
            if args.dry_run_out:
                args.dry_run_out.parent.mkdir(parents=True, exist_ok=True)
                args.dry_run_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        if args.source == "avgen-video":
            if args.per_model < 1:
                dataset_fetch_parser.error("--per-model must be at least 1")
            if args.max_video_bytes < 1:
                dataset_fetch_parser.error("--max-video-bytes must be at least 1")
            payload = download_public_avgen_video_sample(
                args.out_root,
                models=_parse_csv(args.models) if args.models else None,
                categories=_parse_csv(args.categories) if args.categories else None,
                per_model=args.per_model,
                split=args.split,
                api_url=args.api_url,
                timeout_seconds=args.timeout_seconds,
                max_video_bytes=args.max_video_bytes,
            )
        elif args.source == "defactify":
            if args.rows < 1:
                dataset_fetch_parser.error("--rows must be at least 1")
            if args.offset < 0:
                dataset_fetch_parser.error("--offset must be non-negative")
            payload = download_public_defactify_sample(
                args.out_root,
                rows=args.rows,
                offset=args.offset,
                split=args.split,
                config=args.config,
                rows_url=args.rows_url,
                timeout_seconds=args.timeout_seconds,
            )
        elif args.source == "forgespectrum":
            if args.rows < 1:
                dataset_fetch_parser.error("--rows must be at least 1")
            if args.offset < 0:
                dataset_fetch_parser.error("--offset must be non-negative")
            payload = download_public_forgespectrum_sample(
                args.out_root,
                rows=args.rows,
                offset=args.offset,
                split=args.split,
                config=args.config,
                rows_url=args.rows_url,
                timeout_seconds=args.timeout_seconds,
            )
        elif args.source == "x-aigd":
            if args.rows < 1:
                dataset_fetch_parser.error("--rows must be at least 1")
            if args.offset < 0:
                dataset_fetch_parser.error("--offset must be non-negative")
            payload = download_public_x_aigd_sample(
                args.out_root,
                rows=args.rows,
                offset=args.offset,
                split=args.split,
                config=args.config,
                rows_url=args.rows_url,
                timeout_seconds=args.timeout_seconds,
            )
        elif args.source == "project1":
            if args.rows < 1:
                dataset_fetch_parser.error("--rows must be at least 1")
            if args.split not in {"train", "val"}:
                dataset_fetch_parser.error("--source project1 supports only --split train or --split val")
            project1_kwargs = {"rows": args.rows, "split": args.split, "timeout_seconds": args.timeout_seconds}
            if args.zip_url:
                project1_kwargs["zip_url"] = args.zip_url
            payload = download_public_project1_sample(args.out_root, **project1_kwargs)
        else:
            if args.rows < 1:
                dataset_fetch_parser.error("--rows must be at least 1")
            if args.offset < 0:
                dataset_fetch_parser.error("--offset must be non-negative")
            payload = download_public_aigc_sample(
                args.out_root,
                rows=args.rows,
                offset=args.offset,
                split=args.split,
                config=args.config,
                rows_url=args.rows_url,
                timeout_seconds=args.timeout_seconds,
            )
        if args.summary_out:
            if args.source == "avgen-video":
                write_public_avgen_video_sample_summary(args.summary_out, payload)
            elif args.source == "defactify":
                write_public_defactify_sample_summary(args.summary_out, payload)
            elif args.source == "forgespectrum":
                write_public_forgespectrum_sample_summary(args.summary_out, payload)
            elif args.source == "x-aigd":
                write_public_x_aigd_sample_summary(args.summary_out, payload)
            elif args.source == "project1":
                write_public_project1_sample_summary(args.summary_out, payload)
            else:
                write_public_aigc_sample_summary(args.summary_out, payload)
        print(json.dumps({"root": payload["root"], "csv": payload["csv"], "downloaded": payload["downloaded"], "errors": len(object_list(payload.get("errors")))}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "dataset-import":
        try:
            payload = write_imported_manifest(args.input, args.out, root=args.root, preset=args.preset)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return CLI_EXIT_CODES["invalid_manifest"]
        print(json.dumps({"out": str(args.out), "records": len(object_list(payload.get("records")))}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "dataset":
        recursive = not args.no_recursive
        summary, _ = write_manifest(args.folder, args.manifest_out, recursive=recursive, include_fingerprints=args.fingerprints)
        if args.schema_out:
            write_ground_truth_schema(args.schema_out)
        if args.checksum_out:
            write_checksum_manifest(args.folder, args.checksum_out, recursive=recursive)
        if args.audit_out:
            write_audit(args.folder, args.audit_out, recursive=recursive)
        if args.provenance_json_out or args.provenance_html_out:
            provenance = build_provenance_report(args.folder, recursive=recursive)
            if args.provenance_json_out:
                write_provenance_report(args.provenance_json_out, provenance)
            if args.provenance_html_out:
                write_provenance_html(args.provenance_html_out, provenance)
        if args.split_out:
            try:
                train_ratio, val_ratio, test_ratio = _parse_split_ratios(args.split_ratios)
            except argparse.ArgumentTypeError as exc:
                dataset_parser.error(str(exc))
            write_split_plan(
                args.folder,
                args.split_out,
                recursive=recursive,
                train_ratio=train_ratio,
                val_ratio=val_ratio,
                test_ratio=test_ratio,
                seed=args.split_seed,
            )
        if args.robustness_out:
            write_robustness_plan(args.folder, args.robustness_out, recursive=recursive)
        print(json.dumps(summary.to_json(), ensure_ascii=False, indent=2))
        return 0
    return None
