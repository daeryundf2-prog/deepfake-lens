#!/usr/bin/env python3
from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import pkgutil
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.deepfake_claim_strength_gate import run_claim_strength_check

SCOPE_ROOTS = {
    "deepfake": ["deepfake_lens", "scripts"],
}

SCOPE_PACKAGES = {
    "deepfake": ["deepfake_lens"],
}


def run_command(label: str, command: list[str]) -> dict[str, Any]:
    print(f"\n==> {label}")
    print("$ " + " ".join(command))
    completed = subprocess.run(command, cwd=REPO_ROOT, check=False)
    return {"id": label, "command": command, "returncode": completed.returncode}


def unique_roots(scope: str) -> list[str]:
    roots: list[str] = []
    for root in SCOPE_ROOTS[scope]:
        if root not in roots:
            roots.append(root)
    return roots


def compile_scope(scope: str) -> dict[str, Any]:
    return run_command("compileall", [sys.executable, "-m", "compileall", "-q", *unique_roots(scope)])


def run_ruff(scope: str, *, require_ruff: bool) -> dict[str, Any]:
    command = ruff_command(scope)
    if command is None:
        message = "ruff is not installed; install with: uv sync --dev"
        print(f"\n==> ruff_check\nWARN: {message}")
        return {"id": "ruff_check", "skipped": not require_ruff, "returncode": 1 if require_ruff else 0, "message": message}
    return run_command("ruff_check", command)


def ruff_command(scope: str) -> list[str] | None:
    roots = unique_roots(scope)
    if importlib.util.find_spec("ruff") is not None:
        return [sys.executable, "-m", "ruff", "check", *roots]
    if shutil.which("uv") is not None:
        return ["uv", "run", "--extra", "dev", "ruff", "check", *roots]
    return None


def iter_importable_modules(package_name: str) -> list[str]:
    package = importlib.import_module(package_name)
    package_paths = getattr(package, "__path__", None)
    names = [package_name]
    if package_paths is None:
        return names
    for module_info in pkgutil.walk_packages(package_paths, package_name + "."):
        parts = module_info.name.split(".")
        if "tests" in parts or module_info.name.endswith(".__main__"):
            continue
        names.append(module_info.name)
    return names


def run_import_sweep(scope: str) -> dict[str, Any]:
    print("\n==> import_sweep")
    imported: list[str] = []
    failures: list[str] = []
    for package_name in SCOPE_PACKAGES[scope]:
        try:
            module_names = iter_importable_modules(package_name)
        except Exception as exc:  # pragma: no cover - defensive summary path
            failures.append(f"{package_name}: {exc}")
            continue
        for module_name in module_names:
            try:
                importlib.import_module(module_name)
                imported.append(module_name)
            except Exception as exc:  # pragma: no cover - output is tested through command return
                failures.append(f"{module_name}: {exc}")
    if failures:
        for failure in failures:
            print(f"ERROR: {failure}", file=sys.stderr)
    print(f"Imported {len(imported)} modules.")
    return {"id": "import_sweep", "returncode": 1 if failures else 0, "imported": len(imported), "failures": failures}


def run_tests(args: argparse.Namespace) -> list[dict[str, Any]]:
    if args.skip_tests:
        return [{"id": "tests", "skipped": True, "returncode": 0}]
    results: list[dict[str, Any]] = []
    if args.scope == "deepfake" and not args.skip_deepfake_tests:
        results.append(
            run_command(
                "deepfake_t12_regression_tests",
                [
                    sys.executable,
                    "-m",
                    "unittest",
                    "deepfake_lens.tests.test_quality_bundle_task12",
                    "deepfake_lens.tests.test_job_status_terminal_quality",
                    "deepfake_lens.tests.test_path_list_boundary_quality",
                    "deepfake_lens.tests.test_report_artifact_validation_quality",
                ],
            )
        )
        results.append(run_command("deepfake_unit_tests", [sys.executable, "-m", "unittest", "discover", "deepfake_lens/tests"]))
    return results


def run_security_check(scope: str, security_out: Path | None) -> dict[str, Any] | None:
    if security_out is None or scope != "deepfake":
        return None
    security_out.parent.mkdir(parents=True, exist_ok=True)
    return run_command("deepfake_security", [sys.executable, "-m", "deepfake_lens", "security", "--out", str(security_out)])


def run_diff_checks(*, skip_diff: bool) -> list[dict[str, Any]]:
    if skip_diff:
        return [{"id": "diff_hygiene", "skipped": True, "returncode": 0}]
    return [
        run_command("diff_hygiene_unstaged", ["git", "diff", "--check"]),
        run_command("diff_hygiene_staged", ["git", "diff", "--cached", "--check"]),
    ]


def collect_worktree_audit() -> dict[str, Any]:
    completed = subprocess.run(
        ["git", "status", "--short"],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    entries = []
    for line in completed.stdout.splitlines():
        if not line:
            continue
        entries.append({"status": line[:2], "path": line[3:] if len(line) > 3 else line})
    return {
        "version": "worktree-audit-v1",
        "returncode": completed.returncode,
        "dirty": bool(entries),
        "entries": entries,
        "note": "Audit only; unrelated dirty files are reported but do not fail the quality gate.",
    }


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the repository static quality gate.")
    parser.add_argument("--scope", choices=sorted(SCOPE_ROOTS), default="deepfake", help="first-party scope to verify")
    parser.add_argument("--require-ruff", action="store_true", help="fail when ruff is unavailable")
    parser.add_argument("--skip-tests", action="store_true", help="skip all unit test commands")
    parser.add_argument("--skip-deepfake-tests", action="store_true", help="skip Deepfake Lens unit tests")
    parser.add_argument("--skip-diff", action="store_true", help="skip git diff whitespace checks")
    parser.add_argument("--security-out", type=Path, help="write Deepfake Lens security report to this path")
    parser.add_argument("--json-out", type=Path, help="write quality-gate summary JSON")
    parser.add_argument("--worktree-out", type=Path, help="write worktree residue audit JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    results: list[dict[str, Any]] = [
        compile_scope(args.scope),
        run_ruff(args.scope, require_ruff=args.require_ruff),
        run_import_sweep(args.scope),
    ]
    results.extend(run_tests(args))
    security_result = run_security_check(args.scope, args.security_out)
    if security_result is not None:
        results.append(security_result)
    claim_strength_result = run_claim_strength_check(args.scope)
    if claim_strength_result is not None:
        results.append(claim_strength_result)
    results.extend(run_diff_checks(skip_diff=args.skip_diff))

    worktree = collect_worktree_audit()
    if args.worktree_out:
        write_json(args.worktree_out, worktree)

    failures = [result["id"] for result in results if int(result.get("returncode", 0)) != 0]
    summary = {
        "version": "quality-gate-v1",
        "scope": args.scope,
        "passed": not failures,
        "failures": failures,
        "results": results,
        "worktree": worktree,
    }
    if args.json_out:
        write_json(args.json_out, summary)
    print("\nQuality gate " + ("passed." if not failures else "failed: " + ", ".join(failures)))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
