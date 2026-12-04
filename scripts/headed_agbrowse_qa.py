#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# ///
# How to run:
# PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" python scripts/headed_agbrowse_qa.py --help
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit


REPO_ROOT: Final = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.headed_agbrowse_qa_core import run_qa
from scripts.headed_agbrowse_qa_types import QaConfig


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run owned headed agbrowse QA against the real local Deepfake Lens "
            "workbench and capture T9 evidence."
        )
    )
    _ = parser.add_argument(
        "--app-url",
        default="http://127.0.0.1",
        help="loopback app base URL without port",
    )
    _ = parser.add_argument("--app-port", type=int, required=True)
    _ = parser.add_argument("--cdp-port", type=int, required=True)
    _ = parser.add_argument("--evidence-dir", type=Path, required=True)
    _ = parser.add_argument("--language", choices=("en", "ko"), default="ko")
    _ = parser.add_argument("--fixture-folder", type=Path, required=True)
    _ = parser.add_argument("--scan-timeout-ms", type=int, default=60000)
    args = parser.parse_args(argv)
    _validate_args(parser, args)
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config = QaConfig(
        app_url=args.app_url.rstrip("/"),
        app_port=args.app_port,
        cdp_port=args.cdp_port,
        evidence_dir=args.evidence_dir.resolve(),
        language=args.language,
        fixture_folder=args.fixture_folder.resolve(),
        repo_root=REPO_ROOT,
        scan_timeout_ms=args.scan_timeout_ms,
    )
    return 0 if run_qa(config) else 1


def _validate_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    parsed = urlsplit(args.app_url)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("--app-url must be an HTTP loopback URL")
    if parsed.port is not None or parsed.path not in {"", "/"}:
        parser.error("--app-url must omit port and path; use --app-port")
    if not 1024 <= args.app_port <= 65535 or not 1024 <= args.cdp_port <= 65535:
        parser.error("ports must be between 1024 and 65535")
    if args.app_port == args.cdp_port:
        parser.error("--app-port and --cdp-port must differ")
    if args.scan_timeout_ms < 1000:
        parser.error("--scan-timeout-ms must be at least 1000")
    if not args.fixture_folder.is_dir():
        parser.error("--fixture-folder must be an existing directory")
    if shutil.which("agbrowse") is None:
        parser.error("agbrowse is required")


if __name__ == "__main__":
    raise SystemExit(main())
