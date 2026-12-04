#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _build_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(REPO_ROOT)
    return env


def calibrate_threshold_cli(
    data_root: Path,
    *,
    model_path: Path | None = None,
    manifest_path: Path | None = None,
    target_fpr: float = 0.01,
    out_dir: Path = Path("artifacts/calibration"),
) -> dict[str, object]:
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "threshold-profile.json"
    cmd = [
        sys.executable, "-m", "deepfake_lens", "calibrate",
        str(data_root),
        "--target-fpr", str(target_fpr),
        "--out", str(out_path),
    ]
    if model_path:
        cmd.extend(["--model-path", str(model_path)])
    if manifest_path:
        cmd.extend(["--manifest", str(manifest_path)])
    cmd.extend(["--pixel", "deep"])
    result = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, env=_build_env())
    status = "success" if result.returncode == 0 else "failed"
    return {
        "command": " ".join(cmd),
        "status": status,
        "exit_code": result.returncode,
        "stdout_tail": result.stdout[-500:] if result.stdout else "",
        "stderr_tail": result.stderr[-500:] if result.stderr else "",
        "output_path": str(out_path) if out_path.exists() else "",
    }


def batch_scan_cli(
    evidence_folder: Path,
    *,
    model_path: Path | None = None,
    fusion_profile: Path | None = None,
    calibration: Path | None = None,
    output_dir: Path = Path("artifacts/scan"),
    workers: int = 4,
    pixel_mode: str = "deep",
) -> dict[str, object]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_out = output_dir / "scan-results.json"
    html_out = output_dir / "scan-report.html"
    cache_path = output_dir / "scan-cache.json"
    progress_path = output_dir / "scan-progress.jsonl"
    cmd = [
        sys.executable, "-m", "deepfake_lens", "scan",
        str(evidence_folder),
        "--pixel", pixel_mode,
        "--format", "json",
        "--json-out", str(json_out),
        "--cache", str(cache_path),
        "--workers", str(workers),
        "--progress-jsonl", str(progress_path),
    ]
    if model_path:
        cmd.extend(["--model-path", str(model_path)])
    if fusion_profile:
        cmd.extend(["--fusion-profile", str(fusion_profile)])
    if calibration:
        cmd.extend(["--calibration", str(calibration)])
    result = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, env=_build_env())
    status = "success" if result.returncode == 0 else "failed"
    return {
        "command": " ".join(cmd),
        "status": status,
        "exit_code": result.returncode,
        "stdout_tail": result.stdout[-500:] if result.stdout else "",
        "stderr_tail": result.stderr[-500:] if result.stderr else "",
        "json_output": str(json_out) if json_out.exists() else "",
        "html_output": str(html_out) if html_out.exists() else "",
        "cache_path": str(cache_path) if cache_path.exists() else "",
        "progress_path": str(progress_path) if progress_path.exists() else "",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run calibration and batch scan for center operations.")
    sub = parser.add_subparsers(dest="command")
    cal = sub.add_parser("calibrate", help="calibrate threshold from labeled data")
    cal.add_argument("data_root", type=Path)
    cal.add_argument("--model-path", type=Path)
    cal.add_argument("--manifest", type=Path)
    cal.add_argument("--target-fpr", type=float, default=0.01)
    cal.add_argument("--out-dir", type=Path, default=Path("artifacts/calibration"))
    scn = sub.add_parser("scan", help="batch scan evidence folder")
    scn.add_argument("evidence_folder", type=Path)
    scn.add_argument("--model-path", type=Path)
    scn.add_argument("--fusion-profile", type=Path)
    scn.add_argument("--calibration", type=Path)
    scn.add_argument("--out-dir", type=Path, default=Path("artifacts/scan"))
    scn.add_argument("--workers", type=int, default=4)
    scn.add_argument("--pixel", choices=["deep", "fast", "off"], default="deep")
    args = parser.parse_args(argv)
    if args.command == "calibrate":
        result = calibrate_threshold_cli(
            args.data_root,
            model_path=args.model_path,
            manifest_path=args.manifest,
            target_fpr=args.target_fpr,
            out_dir=args.out_dir,
        )
    elif args.command == "scan":
        result = batch_scan_cli(
            args.evidence_folder,
            model_path=args.model_path,
            fusion_profile=args.fusion_profile,
            calibration=args.calibration,
            output_dir=args.out_dir,
            workers=args.workers,
            pixel_mode=args.pixel,
        )
    else:
        parser.print_help()
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("status") == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
