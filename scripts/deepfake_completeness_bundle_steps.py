from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from deepfake_lens.claim_status_contract import FORBIDDEN_CLAIM_RG_PATTERN
from scripts.deepfake_completeness_bundle_core import BundleCommandError
from scripts.deepfake_completeness_bundle_core import BundlePaths
from scripts.deepfake_completeness_bundle_core import REPO_ROOT
from scripts.deepfake_completeness_bundle_core import run_logged


def record_baseline(paths: BundlePaths) -> None:
    write_agbrowse_availability(paths)
    baseline = paths.evidence_root / "baseline-inventory.txt"
    with baseline.open("w", encoding="utf-8") as output:
        output.write(f"repo={REPO_ROOT}\n")
        _ = subprocess.run(
            ["git", "status", "--short", "--branch"],
            cwd=REPO_ROOT,
            stdout=output,
            stderr=subprocess.STDOUT,
            check=False,
        )
        tracked = subprocess.run(
            ["git", "ls-files"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        output.write(f"tracked_files={len(tracked.stdout.splitlines())}\n")
        all_files = [
            path
            for path in REPO_ROOT.rglob("*")
            if ".git" not in path.parts and path.is_file()
        ]
        output.write(f"workspace_files={len(all_files)}\n")
    run_logged(
        [sys.executable, "-m", "deepfake_lens", "--help"],
        paths.evidence_root / "cli-help.txt",
    )


def write_agbrowse_availability(paths: BundlePaths) -> None:
    path = shutil.which("agbrowse")
    with (paths.evidence_root / "agbrowse-availability.txt").open(
        "w", encoding="utf-8"
    ) as output:
        output.write(f"agbrowse path: {path or 'not found'}\n")
        if path is not None:
            _ = subprocess.run(
                ["agbrowse", "--help"],
                cwd=REPO_ROOT,
                stdout=output,
                stderr=subprocess.STDOUT,
                check=False,
            )


def run_unit_static_checks(paths: BundlePaths) -> None:
    run_logged(
        [sys.executable, "-m", "unittest", "discover", "deepfake_lens/tests"],
        paths.evidence_root / "unittest-discover.txt",
    )
    if shutil.which("uv"):
        ruff_command = [
            "uv",
            "run",
            "--extra",
            "dev",
            "ruff",
            "check",
            "deepfake_lens",
            "scripts",
        ]
    else:
        ruff_command = [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "deepfake_lens",
            "scripts",
        ]
    run_logged(ruff_command, paths.evidence_root / "ruff-check.txt")
    run_js_checks(paths.evidence_root / "js-check.txt")


def run_js_checks(output_path: Path) -> None:
    failed: list[str] = []
    with output_path.open("w", encoding="utf-8") as output:
        for js_file in sorted((REPO_ROOT / "deepfake_lens").glob("webapp_index*.js")):
            output.write(f"Checking: {js_file.name}\n")
            completed = subprocess.run(
                ["node", "--check", str(js_file)],
                cwd=REPO_ROOT,
                stdout=output,
                stderr=subprocess.STDOUT,
                check=False,
            )
            if completed.returncode != 0:
                failed.append(js_file.name)
    if failed:
        raise AssertionError("node --check failed: " + ", ".join(failed))


def run_quality_steps(paths: BundlePaths) -> None:
    run_logged(
        [
            sys.executable,
            "scripts/web_smoke.py",
            "--folder",
            str(paths.folder),
            "--out",
            str(paths.out / "web-smoke.json"),
        ],
        paths.evidence_root / "web-smoke.txt",
    )
    run_logged(
        [
            sys.executable,
            "scripts/quality_gate.py",
            "--json-out",
            str(paths.out / "quality-gate.json"),
            "--worktree-out",
            str(paths.out / "worktree-audit.json"),
        ],
        paths.evidence_root / "quality-gate.txt",
    )
    write_claim_scan(paths)
    run_logged(
        [
            sys.executable,
            "-m",
            "unittest",
            "deepfake_lens.tests.test_claim_boundary_completeness",
        ],
        paths.evidence_root / "claim-boundary-tests.txt",
    )


def write_claim_scan(paths: BundlePaths) -> None:
    scan_out = paths.out / "claim-scan.txt"
    scan_out.parent.mkdir(parents=True, exist_ok=True)
    with scan_out.open("w", encoding="utf-8") as output:
        completed = subprocess.run(
            [
                "rg",
                "-n",
                FORBIDDEN_CLAIM_RG_PATTERN,
                "README.md",
                "docs",
                "deepfake_lens",
                "scripts",
                "pyproject.toml",
            ],
            cwd=REPO_ROOT,
            stdout=output,
            stderr=subprocess.STDOUT,
            check=False,
        )
    if completed.returncode not in (0, 1):
        raise BundleCommandError(
            [
                "rg",
                "-n",
                FORBIDDEN_CLAIM_RG_PATTERN,
                "README.md",
                "docs",
                "deepfake_lens",
                "scripts",
                "pyproject.toml",
            ],
            completed.returncode,
            scan_out,
        )
    shutil.copyfile(scan_out, paths.evidence_root / "forbidden-claim-scan.txt")
