#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final


REPO_ROOT: Final = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.deepfake_completeness_browser import (
    BrowserCommandError,
    VIEWPORTS,
    copy_screenshot_png as copy_screenshot_png,
    run_browser_qa,
    validate_browser_layouts as validate_browser_layouts,
)
from scripts.web_smoke import browser_evidence_status


CLAIM_PATTERN: Final = (
    "production-ready|court-certified|forensically proven|guaranteed integrity|"
    "automated court-grade|fully verified|deepfake proven|fake confirmed|"
    "authentic confirmed|legally admissible|commercial-grade|"
    "external-verification-supported|L4|L4\\.5|법적 확정|딥페이크 확정|진위 확정"
)


@dataclass(frozen=True, slots=True)
class BundlePaths:
    folder: Path
    out: Path
    evidence_root: Path

    @property
    def browser_dir(self) -> Path:
        return self.evidence_root / "browser"


class BundleCommandError(RuntimeError):
    def __init__(self, command: list[str], returncode: int, output_path: Path | None) -> None:
        target = f" see {output_path}" if output_path is not None else ""
        super().__init__(f"command failed ({returncode}): {' '.join(command)}{target}")


def command_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def run_logged(command: list[str], output_path: Path) -> None:
    print("Running: " + " ".join(command), flush=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as output:
        completed = subprocess.run(
            command,
            cwd=REPO_ROOT,
            env=command_env(),
            stdout=output,
            stderr=subprocess.STDOUT,
            check=False,
        )
    if completed.returncode != 0:
        raise BundleCommandError(command, completed.returncode, output_path)


def required_artifacts(paths: BundlePaths) -> tuple[Path, ...]:
    artifacts = [
        paths.out / "quality-gate.json",
        paths.out / "web-smoke.json",
        paths.out / "worktree-audit.json",
        paths.out / "bundle-regression-summary.json",
        paths.out / "claim-scan.txt",
        paths.out / "cleanup-receipt.txt",
        paths.evidence_root / "cli-help.txt",
        paths.evidence_root / "unittest-discover.txt",
        paths.evidence_root / "ruff-check.txt",
        paths.evidence_root / "js-check.txt",
        paths.browser_dir / "final-server-ready.txt",
        paths.browser_dir / "final-agbrowse-start.txt",
        paths.browser_dir / "final-toggle-ko.json",
        paths.browser_dir / "final-cleanup.txt",
    ]
    for width, _height in VIEWPORTS:
        artifacts.extend(
            [
                paths.browser_dir / f"final-{width}-snapshot.txt",
                paths.browser_dir / f"final-{width}-screenshot.json",
                paths.browser_dir / f"final-{width}.png",
                paths.browser_dir / f"final-{width}-console.txt",
                paths.browser_dir / f"final-{width}-layout.json",
            ]
        )
    return tuple(artifacts)


def ensure_required_artifacts(paths: BundlePaths) -> None:
    missing = [path for path in required_artifacts(paths) if not path.exists() or path.stat().st_size == 0]
    if missing:
        details = "\n".join(str(path) for path in missing)
        raise AssertionError("missing required bundle artifacts:\n" + details)


def build_bundle_regression_summary(paths: BundlePaths) -> dict[str, object]:
    web_smoke = json.loads((paths.out / "web-smoke.json").read_text(encoding="utf-8"))
    if not isinstance(web_smoke, dict):
        raise AssertionError("web smoke artifact must be a JSON object")
    coverage = web_smoke.get("regression_checks")
    if not isinstance(coverage, dict):
        raise AssertionError("web smoke artifact missing regression_checks")
    return {
        "version": "deepfake-completeness-regression-summary-v1",
        "web_smoke_passed": bool(web_smoke.get("passed")),
        "coverage": {str(key): bool(value) for key, value in coverage.items()},
        "browser_evidence": browser_evidence_status(paths.browser_dir),
    }


def write_bundle_regression_summary(paths: BundlePaths) -> None:
    summary_path = paths.out / "bundle-regression-summary.json"
    summary_path.write_text(
        json.dumps(build_bundle_regression_summary(paths), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def record_baseline(paths: BundlePaths) -> None:
    write_agbrowse_availability(paths)
    baseline = paths.evidence_root / "baseline-inventory.txt"
    with baseline.open("w", encoding="utf-8") as output:
        output.write(f"repo={REPO_ROOT}\n")
        _ = subprocess.run(["git", "status", "--short", "--branch"], cwd=REPO_ROOT, stdout=output, stderr=subprocess.STDOUT, check=False)
        tracked = subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, capture_output=True, text=True, check=False)
        output.write(f"tracked_files={len(tracked.stdout.splitlines())}\n")
        all_files = [path for path in REPO_ROOT.rglob("*") if ".git" not in path.parts and path.is_file()]
        output.write(f"workspace_files={len(all_files)}\n")
    run_logged([sys.executable, "-m", "deepfake_lens", "--help"], paths.evidence_root / "cli-help.txt")


def write_agbrowse_availability(paths: BundlePaths) -> None:
    path = shutil.which("agbrowse")
    with (paths.evidence_root / "agbrowse-availability.txt").open("w", encoding="utf-8") as output:
        output.write(f"agbrowse path: {path or 'not found'}\n")
        if path is not None:
            _ = subprocess.run(["agbrowse", "--help"], cwd=REPO_ROOT, stdout=output, stderr=subprocess.STDOUT, check=False)


def run_unit_static_checks(paths: BundlePaths) -> None:
    run_logged([sys.executable, "-m", "unittest", "discover", "deepfake_lens/tests"], paths.evidence_root / "unittest-discover.txt")
    if shutil.which("uv"):
        ruff_command = ["uv", "run", "--extra", "dev", "ruff", "check", "deepfake_lens", "scripts"]
    else:
        ruff_command = [sys.executable, "-m", "ruff", "check", "deepfake_lens", "scripts"]
    run_logged(ruff_command, paths.evidence_root / "ruff-check.txt")
    run_js_checks(paths.evidence_root / "js-check.txt")


def run_js_checks(output_path: Path) -> None:
    failed: list[str] = []
    with output_path.open("w", encoding="utf-8") as output:
        for js_file in sorted((REPO_ROOT / "deepfake_lens").glob("webapp_index*.js")):
            output.write(f"Checking: {js_file.name}\n")
            completed = subprocess.run(["node", "--check", str(js_file)], cwd=REPO_ROOT, stdout=output, stderr=subprocess.STDOUT, check=False)
            if completed.returncode != 0:
                failed.append(js_file.name)
    if failed:
        raise AssertionError("node --check failed: " + ", ".join(failed))


def run_quality_steps(paths: BundlePaths) -> None:
    run_logged([sys.executable, "scripts/web_smoke.py", "--folder", str(paths.folder), "--out", str(paths.out / "web-smoke.json")], paths.evidence_root / "web-smoke.txt")
    run_logged(
        [sys.executable, "scripts/quality_gate.py", "--json-out", str(paths.out / "quality-gate.json"), "--worktree-out", str(paths.out / "worktree-audit.json")],
        paths.evidence_root / "quality-gate.txt",
    )
    write_claim_scan(paths)
    run_logged([sys.executable, "-m", "unittest", "deepfake_lens.tests.test_claim_boundary_completeness"], paths.evidence_root / "claim-boundary-tests.txt")


def write_claim_scan(paths: BundlePaths) -> None:
    scan_out = paths.out / "claim-scan.txt"
    scan_out.parent.mkdir(parents=True, exist_ok=True)
    with scan_out.open("w", encoding="utf-8") as output:
        completed = subprocess.run(
            ["rg", "-n", CLAIM_PATTERN, "README.md", "docs", "deepfake_lens"],
            cwd=REPO_ROOT,
            stdout=output,
            stderr=subprocess.STDOUT,
            check=False,
        )
    if completed.returncode not in (0, 1):
        raise BundleCommandError(["rg", "-n", CLAIM_PATTERN, "README.md", "docs", "deepfake_lens"], completed.returncode, scan_out)
    shutil.copyfile(scan_out, paths.evidence_root / "forbidden-claim-scan.txt")


def parse_args(argv: list[str] | None) -> tuple[BundlePaths, bool]:
    parser = argparse.ArgumentParser(description="Create a rerunnable Deepfake Lens completeness evidence bundle.")
    parser.add_argument("--folder", type=Path, default=REPO_ROOT / "fixtures" / "deepfake-lens-sample")
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "artifacts" / "quality-gate" / "completeness-uplift-20260627")
    parser.add_argument("--evidence-root", type=Path, default=REPO_ROOT / ".omo" / "evidence" / "deepfake-lens-completeness-uplift-20260627")
    parser.add_argument("--headed-browser", action="store_true")
    args = parser.parse_args(argv)
    return BundlePaths(folder=args.folder, out=args.out, evidence_root=args.evidence_root), bool(args.headed_browser)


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
    except (AssertionError, BrowserCommandError, BundleCommandError, json.JSONDecodeError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print("Completeness evidence bundle generated successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
