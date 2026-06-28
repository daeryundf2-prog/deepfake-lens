from __future__ import annotations

import re
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Final

from deepfake_lens import release as release_module


ROOT: Final = Path(__file__).resolve().parents[2]
STALE_MARKER: Final = "NON-AUTHORITATIVE_STALE_FORM:"


class CliDodCommandCurrentTest(unittest.TestCase):
    def test_docs_do_not_reference_obsolete_deepfake_lens_dod_flags(self) -> None:
        violations: list[str] = []
        patterns = (
            re.compile(r"\b(?:python\s+-m\s+deepfake_lens|deepfake_lens(?:\.cli)?)\s+claim-policy\s+--evidence\b"),
            re.compile(r"\b(?:python\s+-m\s+deepfake_lens|deepfake_lens(?:\.cli)?)\s+release\s+--evidence\b"),
            re.compile(r"\b(?:python\s+-m\s+deepfake_lens|deepfake_lens(?:\.cli)?)\s+benchmark\s+.*\s--out\b"),
        )

        for path in _deepfake_lens_docs():
            for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if STALE_MARKER in line:
                    continue
                if any(pattern.search(line) for pattern in patterns):
                    violations.append(f"{path.relative_to(ROOT)}:{line_number}:{line.strip()}")

        self.assertEqual([], violations)

    def test_release_check_commands_include_current_dod_command_inventory(self) -> None:
        commands = release_module.RELEASE_CHECK_COMMANDS

        _assert_command_shape(
            self,
            commands,
            "claim-policy",
            required=("--scan-json", "--holdout-report", "--source-eval", "--benchmark", "--out"),
            forbidden=("--evidence",),
        )
        _assert_command_shape(
            self,
            commands,
            "release",
            required=("--out", "--pipx-check-out", "--bundle-dir"),
            forbidden=("--evidence",),
        )
        _assert_command_shape(
            self,
            commands,
            "benchmark",
            required=("fixtures/deepfake-lens-sample", "--manifest", "--json-out", "--md-out", "--html-out"),
            forbidden=(" --out ",),
        )
        _assert_command_shape(
            self,
            commands,
            "readiness",
            required=(
                "--release-json",
                "--scan-json",
                "--benchmark-json",
                "--claim-policy-json",
                "--security-json",
                "--source-eval-json",
                "--audio-json",
                "--video-json",
                "--web-smoke-json",
                "--quality-json",
                "--out",
                "--md-out",
            ),
            forbidden=(),
        )
        _assert_command_shape(
            self,
            commands,
            "dataset-validate",
            required=("artifacts/manifest.json", "--root", "--out"),
            forbidden=(),
        )
        _assert_command_shape(
            self,
            commands,
            "content-provenance",
            required=("fixtures/deepfake-lens-sample", "--out"),
            forbidden=(),
        )

    def test_current_dod_commands_have_cli_help(self) -> None:
        for command in ("claim-policy", "release", "benchmark", "readiness", "dataset-validate", "content-provenance"):
            with self.subTest(command=command):
                result = subprocess.run(
                    [sys.executable, "-m", "deepfake_lens.cli", command, "--help"],
                    check=False,
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                )

                self.assertEqual(0, result.returncode, result.stderr)
                self.assertIn(f"usage: deepfake-lens {command}", result.stdout)
                self.assertNotIn("unrecognized arguments", result.stderr)


def _deepfake_lens_docs() -> list[Path]:
    docs_root = ROOT / "docs"
    return sorted(docs_root.glob("deepfake-lens-*.md"))


def _assert_command_shape(
    test_case: unittest.TestCase,
    commands: list[str],
    command_name: str,
    *,
    required: tuple[str, ...],
    forbidden: tuple[str, ...],
) -> None:
    matching = [command for command in commands if _is_release_command(command, command_name)]
    test_case.assertTrue(matching, f"missing release checklist command for {command_name}")
    joined = "\n".join(matching)
    for token in required:
        test_case.assertIn(token, joined)
    for token in forbidden:
        test_case.assertNotIn(token, joined)


def _is_release_command(command: str, command_name: str) -> bool:
    parts = command.split()
    return len(parts) >= 4 and parts[:4] == ["python", "-m", "deepfake_lens", command_name]


if __name__ == "__main__":
    unittest.main()
