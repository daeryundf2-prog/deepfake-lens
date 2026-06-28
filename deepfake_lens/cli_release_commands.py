from __future__ import annotations

import argparse
from collections.abc import Mapping

from .cli_shared import *

def dispatch_release_commands(args: argparse.Namespace, parsers: Mapping[str, argparse.ArgumentParser]) -> int | None:
    if args.command == "release":
        payload = write_release_checklist(Path.cwd(), args.out)
        if args.pipx_check_out:
            payload["pipx_check"] = write_pipx_install_check(Path.cwd(), args.pipx_check_out)
        if args.bundle_dir:
            payload["bundle"] = write_release_bundle(Path.cwd(), args.bundle_dir)
        print(json.dumps({"out": str(args.out), "entrypoint_present": payload["entrypoint_present"]}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "evidence-boundary":
        payload = write_evidence_boundary_report(args.readiness, args.out)
        if args.md_out:
            write_evidence_boundary_markdown(args.md_out, payload)
        print(
            json.dumps(
                {
                    "out": str(args.out),
                    "pipeline_status": payload["pipeline_status"],
                    "claim_status": payload["claim_status"],
                    "status": payload["status"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2 if payload["status"] == "blocked_missing_evidence" else 0
    if args.command == "readiness":
        payload = write_readiness_report(
            args.out,
            Path.cwd(),
            release_path=args.release_json,
            scan_path=args.scan_json,
            benchmark_path=args.benchmark_json,
            claim_policy_path=args.claim_policy_json,
            security_path=args.security_json,
            source_eval_path=args.source_eval_json,
            audio_path=args.audio_json,
            video_path=args.video_json,
            web_smoke_path=args.web_smoke_json,
            quality_path=args.quality_json,
            metric_delta_path=args.metric_delta_json,
        )
        if args.md_out:
            write_readiness_markdown(args.md_out, payload)
        print(json.dumps({"out": str(args.out), "decision": payload["decision"], "overall_score": payload["overall_score"]}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "security":
        payload = write_security_check(Path.cwd(), args.out)
        print(json.dumps({"out": str(args.out), "passed": payload["passed"]}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "web":
        run_server(args.host, args.port, default_folder=args.folder, allow_lan=args.allow_lan)
        return 0
    return None
