from __future__ import annotations

import argparse

from .cli_shared import *


def add_release_parsers(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> dict[str, argparse.ArgumentParser]:
    release_parser = subparsers.add_parser("release", help="write a release readiness checklist")
    release_parser.add_argument("--out", type=Path, required=True)
    release_parser.add_argument("--pipx-check-out", type=Path)
    release_parser.add_argument("--bundle-dir", type=Path)

    readiness_parser = subparsers.add_parser("readiness", help="write a bounded local review readiness report")
    readiness_parser.add_argument("--release-json", type=Path)
    readiness_parser.add_argument("--scan-json", type=Path)
    readiness_parser.add_argument("--benchmark-json", type=Path)
    readiness_parser.add_argument("--claim-policy-json", type=Path)
    readiness_parser.add_argument("--security-json", type=Path)
    readiness_parser.add_argument("--source-eval-json", type=Path)
    readiness_parser.add_argument("--audio-json", type=Path)
    readiness_parser.add_argument("--video-json", type=Path)
    readiness_parser.add_argument("--web-smoke-json", type=Path)
    readiness_parser.add_argument("--quality-json", type=Path)
    readiness_parser.add_argument("--metric-delta-json", type=Path)
    readiness_parser.add_argument("--out", type=Path, required=True)
    readiness_parser.add_argument("--md-out", type=Path)

    evidence_boundary_parser = subparsers.add_parser("evidence-boundary", help="write the current public-evidence claim boundary")
    evidence_boundary_parser.add_argument("--readiness", type=Path, required=True)
    evidence_boundary_parser.add_argument("--out", type=Path, required=True)
    evidence_boundary_parser.add_argument("--md-out", type=Path)

    security_parser = subparsers.add_parser("security", help="write a local-only security guardrail report")
    security_parser.add_argument("--out", type=Path, required=True)

    web_parser = subparsers.add_parser(
        "web",
        help="start the local evidence review web app",
        description=(
            "Start the localhost Deepfake Lens workbench for candidate signal review. "
            "Analysis output remains an export draft and requires expert review."
        ),
    )
    web_parser.add_argument("--folder", type=Path, help="local media folder to review")
    web_parser.add_argument("--host", default="127.0.0.1", help="loopback host to bind; defaults to 127.0.0.1")
    web_parser.add_argument("--port", type=int, default=8765, help="local port to bind; defaults to 8765")
    web_parser.add_argument(
        "--allow-lan",
        action="store_true",
        help="allow non-localhost binding after explicit operator approval",
    )
    return {
        "release": release_parser,
        "readiness": readiness_parser,
        "evidence-boundary": evidence_boundary_parser,
        "security": security_parser,
        "web": web_parser,
    }
