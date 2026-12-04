#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from deepfake_lens.checkpoint_cache import build_cache_status


def _build_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(REPO_ROOT)
    return env


def run_step(name: str, cmd: list[str], *, cwd: Path = REPO_ROOT) -> dict[str, object]:
    result = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, env=_build_env())
    return {
        "step": name,
        "command": " ".join(cmd),
        "exit_code": result.returncode,
        "stdout_tail": result.stdout[-300:] if result.stdout else "",
        "stderr_tail": result.stderr[-300:] if result.stderr else "",
    }


def run_full_workflow(
    *,
    evidence_folder: Path,
    holdout_root: Path | None = None,
    detector_keys: list[str] | None = None,
    target_fpr: float = 0.01,
    workers: int = 4,
    out_dir: Path = Path("artifacts/center-workflow"),
) -> dict[str, object]:
    out_dir.mkdir(parents=True, exist_ok=True)
    steps: list[dict[str, object]] = []

    # Step 1: Check cache status
    cache_status = build_cache_status()
    steps.append({"step": "cache_status", "checkpoint_count": cache_status["checkpoint_count"]})

    # Step 2: Download detectors (if keys specified)
    if detector_keys:
        download_cmd = [sys.executable, "scripts/download_detectors.py", "--out", str(out_dir / "download-report.json")]
        if detector_keys:
            download_cmd.extend(["--keys", ",".join(detector_keys)])
        steps.append(run_step("download_detectors", download_cmd))

    # Step 3: Build holdout manifest (if holdout root specified)
    if holdout_root and holdout_root.is_dir():
        manifest_cmd = [
            sys.executable, "scripts/build_holdout_manifest.py",
            str(holdout_root),
            "--out", str(out_dir / "holdout-manifest.json"),
        ]
        steps.append(run_step("build_holdout_manifest", manifest_cmd))

    # Step 4: Calibrate threshold (if holdout root specified)
    if holdout_root and holdout_root.is_dir():
        calibrate_cmd = [
            sys.executable, "scripts/center_operations.py", "calibrate",
            str(holdout_root),
            "--target-fpr", str(target_fpr),
            "--out-dir", str(out_dir / "calibration"),
        ]
        steps.append(run_step("calibrate", calibrate_cmd))

    # Step 5: Batch scan evidence
    scan_cmd = [
        sys.executable, "scripts/center_operations.py", "scan",
        str(evidence_folder),
        "--out-dir", str(out_dir / "scan"),
        "--workers", str(workers),
    ]
    steps.append(run_step("batch_scan", scan_cmd))

    # Step 6: Security check
    security_cmd = [
        sys.executable, "-m", "deepfake_lens", "security",
        "--out", str(out_dir / "security-check.json"),
    ]
    steps.append(run_step("security_check", security_cmd))

    # Step 7: Readiness report
    readiness_cmd = [
        sys.executable, "-m", "deepfake_lens", "readiness",
        "--out", str(out_dir / "readiness.json"),
    ]
    steps.append(run_step("readiness", readiness_cmd))

    # Summary
    passed = sum(1 for s in steps if s.get("exit_code", 0) == 0)
    failed = len(steps) - passed

    return {
        "version": "deepfake-lens-center-workflow-v1",
        "out_dir": str(out_dir),
        "evidence_folder": str(evidence_folder),
        "holdout_root": str(holdout_root) if holdout_root else "",
        "target_fpr": target_fpr,
        "workers": workers,
        "total_steps": len(steps),
        "passed": passed,
        "failed": failed,
        "steps": steps,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the full center operations workflow.")
    parser.add_argument("evidence_folder", type=Path, help="folder containing evidence to scan")
    parser.add_argument("--holdout-root", type=Path, help="labeled holdout dataset root for calibration")
    parser.add_argument("--detector-keys", help="comma-separated detector keys to download")
    parser.add_argument("--target-fpr", type=float, default=0.01)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out-dir", type=Path, default=Path("artifacts/center-workflow"))
    args = parser.parse_args(argv)
    detector_keys = args.detector_keys.split(",") if args.detector_keys else None
    report = run_full_workflow(
        evidence_folder=args.evidence_folder,
        holdout_root=args.holdout_root,
        detector_keys=detector_keys,
        target_fpr=args.target_fpr,
        workers=args.workers,
        out_dir=args.out_dir,
    )
    report_path = args.out_dir / "workflow-report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": report["passed"], "failed": report["failed"], "total": report["total_steps"], "report": str(report_path)}, ensure_ascii=False, indent=2))
    return 0 if report["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
