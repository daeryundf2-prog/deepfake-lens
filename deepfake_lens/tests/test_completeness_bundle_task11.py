from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import scripts.deepfake_completeness_runtime as runtime
from scripts.deepfake_completeness_bundle import (
    BundlePaths,
    copy_screenshot_png,
    required_artifacts,
    validate_browser_layouts,
)


class CompletenessBundleTask11Test(unittest.TestCase):
    def test_required_artifacts_include_bundle_outputs_and_browser_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = BundlePaths(
                folder=root / "fixtures",
                out=root / "artifacts",
                evidence_root=root / "evidence",
            )

            required = {path.relative_to(root).as_posix() for path in required_artifacts(paths)}

        self.assertIn("artifacts/quality-gate.json", required)
        self.assertIn("artifacts/web-smoke.json", required)
        self.assertIn("artifacts/worktree-audit.json", required)
        self.assertIn("artifacts/claim-scan.txt", required)
        self.assertIn("artifacts/cleanup-receipt.txt", required)
        self.assertIn("evidence/browser/final-375-snapshot.txt", required)
        self.assertIn("evidence/browser/final-375-screenshot.json", required)
        self.assertIn("evidence/browser/final-375.png", required)
        self.assertIn("evidence/browser/final-375-console.txt", required)
        self.assertIn("evidence/browser/final-375-layout.json", required)

    def test_copy_screenshot_png_uses_json_path_field(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.png"
            screenshot_json = root / "screenshot.json"
            destination = root / "copied.png"
            source.write_bytes(b"png-bytes")
            screenshot_json.write_text(json.dumps({"path": str(source)}), encoding="utf-8")

            copy_screenshot_png(screenshot_json, destination)
            copied = destination.read_bytes()

        self.assertEqual(copied, b"png-bytes")

    def test_validate_browser_layouts_blocks_overflow_and_missing_button_type(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            browser = Path(tmp)
            for width in (375, 768, 1280):
                (browser / f"final-{width}-console.txt").write_text("", encoding="utf-8")
                (browser / f"final-{width}-layout.json").write_text(
                    json.dumps(
                        {
                            "pageHorizontalOverflow": width == 375,
                            "clientWidth": width,
                            "hasEvidenceSource": True,
                            "hasCandidates": True,
                            "hasAnalysis": True,
                            "hasVerification": True,
                            "hasExport": True,
                            "hasReport": True,
                            "buttons": [{"text": "Run", "type": ""}],
                        }
                    ),
                    encoding="utf-8",
                )

            with self.assertRaises(AssertionError) as raised:
                validate_browser_layouts(browser)

        message = str(raised.exception)
        self.assertIn("375:overflow", message)
        self.assertIn("375:missing-button-type", message)

    def test_cleanup_reports_unowned_browser_agent_residue_without_terminating_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = BundlePaths(folder=root / "fixtures", out=root / "artifacts", evidence_root=root / "evidence")
            server = _FakeServerProcess()
            with (
                patch.object(runtime.subprocess, "run", _fake_cleanup_run),
                patch.object(runtime, "browser_agent_process_lines", return_value=["9999 agbrowse start --headed"]),
            ):
                residue = runtime.cleanup_runtime(paths, server)
            receipt = (paths.out / "cleanup-receipt.txt").read_text(encoding="utf-8")

        self.assertEqual(server.terminated, 1)
        self.assertIn("browser-agent-process=9999 agbrowse start --headed", residue)
        self.assertIn("runtime_residue=browser-agent-process=9999 agbrowse start --headed", receipt)
        self.assertNotIn("browser_agent_terminated", receipt)


class _FakeServerProcess:
    def __init__(self) -> None:
        self.returncode: int | None = None
        self.terminated = 0
        self.killed = 0

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.terminated += 1
        self.returncode = -15

    def kill(self) -> None:
        self.killed += 1
        self.returncode = -9

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is None:
            raise subprocess.TimeoutExpired(cmd="fake-server", timeout=timeout or 0)
        return self.returncode


def _fake_cleanup_run(
    command: list[str],
    *,
    cwd: Path,
    capture_output: bool,
    text: bool,
    check: bool,
) -> subprocess.CompletedProcess[str]:
    if command[:2] == ["agbrowse", "stop"]:
        return subprocess.CompletedProcess(command, 0, stdout="Chrome stopped\n", stderr="")
    if command[:1] == ["lsof"]:
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="")
    return subprocess.CompletedProcess(command, 1, stdout="", stderr="")


if __name__ == "__main__":
    unittest.main()
