#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Final


REPO_ROOT: Final = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.deepfake_completeness_browser import BrowserCommandError
from scripts.deepfake_completeness_browser import copy_screenshot_png as copy_screenshot_png
from scripts.deepfake_completeness_browser import run_browser_qa
from scripts.deepfake_completeness_browser import (
    validate_browser_layouts as validate_browser_layouts,
)
from scripts.deepfake_completeness_bundle_core import BundleCommandError
from scripts.deepfake_completeness_bundle_core import BundlePaths
from scripts.deepfake_completeness_bundle_core import (
    build_bundle_regression_summary as build_bundle_regression_summary,
)
from scripts.deepfake_completeness_bundle_core import ensure_required_artifacts
from scripts.deepfake_completeness_bundle_core import required_artifacts as required_artifacts
from scripts.deepfake_completeness_bundle_core import write_bundle_regression_summary
from scripts.deepfake_completeness_bundle_steps import record_baseline
from scripts.deepfake_completeness_bundle_steps import run_quality_steps
from scripts.deepfake_completeness_bundle_steps import run_unit_static_checks


def parse_args(argv: list[str] | None) -> tuple[BundlePaths, bool]:
    parser = argparse.ArgumentParser(
        description="Create a rerunnable Deepfake Lens completeness evidence bundle."
    )
    parser.add_argument(
        "--folder", type=Path, default=REPO_ROOT / "fixtures" / "deepfake-lens-sample"
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=REPO_ROOT
        / "artifacts"
        / "quality-gate"
        / "completeness-uplift-20260627",
    )
    parser.add_argument(
        "--evidence-root",
        type=Path,
        default=REPO_ROOT
        / ".omo"
        / "evidence"
        / "deepfake-lens-completeness-uplift-20260627",
    )
    parser.add_argument("--headed-browser", action="store_true")
    args = parser.parse_args(argv)
    return BundlePaths(
        folder=args.folder, out=args.out, evidence_root=args.evidence_root
    ), bool(args.headed_browser)


def main(argv: list[str] | None = None) -> int:
    paths, headed = parse_args(argv)
    paths.out.mkdir(parents=True, exist_ok=True)
    paths.evidence_root.mkdir(parents=True, exist_ok=True)
    paths.browser_dir.mkdir(parents=True, exist_ok=True)
    try:
        record_baseline(paths)
        run_unit_static_checks(paths)
        run_quality_steps(paths)
        run_browser_qa(paths, headed=headed)
        write_bundle_regression_summary(paths)
        ensure_required_artifacts(paths)
    except (
        AssertionError,
        BrowserCommandError,
        BundleCommandError,
        json.JSONDecodeError,
        FileNotFoundError,
    ) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print("Completeness evidence bundle generated successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
