from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final


REPO_ROOT: Final = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.deepfake_completeness_browser import VIEWPORTS
from scripts.web_smoke import browser_evidence_status


@dataclass(frozen=True, slots=True)
class BundlePaths:
    folder: Path
    out: Path
    evidence_root: Path

    @property
    def browser_dir(self) -> Path:
        return self.evidence_root / "browser"


class BundleCommandError(RuntimeError):
    def __init__(
        self, command: list[str], returncode: int, output_path: Path | None
    ) -> None:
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
    missing = [
        path
        for path in required_artifacts(paths)
        if not path.exists() or path.stat().st_size == 0
    ]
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
        json.dumps(
            build_bundle_regression_summary(paths),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
