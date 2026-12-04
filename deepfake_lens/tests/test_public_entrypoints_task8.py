from __future__ import annotations

import importlib
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import tomllib
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Final

from deepfake_lens.cli import main as cli_main
from deepfake_lens.json_types import object_value, string_list
from deepfake_lens.webapp import build_server


ROOT: Final = Path(__file__).resolve().parents[2]
FIXTURE: Final = ROOT / "fixtures" / "deepfake-lens-sample"
ENTRYPOINT: Final = "deepfake_lens.cli:main"
TIMEOUT_SECONDS: Final = 30
def _run_cli(*arguments: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(ROOT)
    return subprocess.run(
        [sys.executable, "-m", "deepfake_lens", *arguments],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=TIMEOUT_SECONDS,
        check=False,
    )


def _write_low_signal_scan(path: Path) -> None:
    payload = {
        "version": "deepfake-lens-scan-report-v1",
        "summary": {"total": 1, "analyzed": 1, "high": 0, "medium": 0, "low": 1},
        "items": [
            {
                "path": "README.md",
                "status": "analyzed",
                "result": {
                    "score": 24,
                    "band": "low",
                    "limitations": ["heuristic candidate signal only"],
                },
            }
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")


class PublicEntrypointsTask8Tests(unittest.TestCase):
    def test_module_help_exposes_commands_and_review_scope(self) -> None:
        # Given: the source checkout is importable without installation changes.
        # When: the public module entrypoint renders top-level help.
        completed = _run_cli("--help")

        # Then: the stable commands and conservative claim scope are visible.
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("usage: deepfake-lens", completed.stdout)
        for command in ("scan", "report", "claim-policy", "web"):
            self.assertIn(command, completed.stdout)
        self.assertIn("candidate signals", completed.stdout)
        self.assertIn("requires expert review", completed.stdout)

    def test_console_script_mapping_resolves_to_source_main(self) -> None:
        # Given: the declared public script mapping in source metadata.
        metadata_payload = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        project = metadata_payload.get("project")
        self.assertIsInstance(project, dict)
        assert isinstance(project, dict)
        scripts = project.get("scripts")
        self.assertIsInstance(scripts, dict)
        assert isinstance(scripts, dict)
        mapping = scripts.get("deepfake-lens")
        self.assertEqual(mapping, ENTRYPOINT)
        self.assertIsInstance(mapping, str)
        assert isinstance(mapping, str)

        # When: the mapping is resolved and its no-command behavior is invoked.
        module_name, separator, attribute_name = mapping.partition(":")
        self.assertEqual(separator, ":")
        resolved_main = getattr(importlib.import_module(module_name), attribute_name)
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            return_code = resolved_main([])

        # Then: metadata points at the imported public main and returns help cleanly.
        self.assertIs(resolved_main, cli_main)
        self.assertEqual(return_code, 0)
        self.assertIn("usage: deepfake-lens", stdout.getvalue())

    def test_web_server_construction_releases_ephemeral_listener(self) -> None:
        # Given: an ephemeral loopback bind with no server thread.
        # When: the public constructor opens and closes the server resource.
        with build_server("127.0.0.1", 0, default_folder=FIXTURE) as server:
            port = int(server.server_address[1])

        # Then: the constructor returned a real port and no listener remains.
        self.assertGreater(port, 0)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(1)
            self.assertNotEqual(probe.connect_ex(("127.0.0.1", port)), 0)

    def test_scan_command_emits_bounded_json_contract(self) -> None:
        # Given: the checked-in mixed-media sample fixture.
        # When: the public scan command is capped at two files.
        completed = _run_cli("scan", str(FIXTURE), "--max-files", "2", "--format", "json")

        # Then: stdout is successful, bounded, schema-bearing JSON.
        self.assertEqual(completed.returncode, 0, completed.stderr)
        payload = json.loads(completed.stdout)
        self.assertIsInstance(payload, dict)
        assert isinstance(payload, dict)
        summary = payload.get("summary")
        self.assertIsInstance(summary, dict)
        assert isinstance(summary, dict)
        items = payload.get("items")
        self.assertIsInstance(items, list)
        assert isinstance(items, list)
        total = summary.get("total")
        self.assertIsInstance(total, int)
        self.assertNotIsInstance(total, bool)
        assert isinstance(total, int) and not isinstance(total, bool)
        self.assertEqual(payload.get("version"), "deepfake-lens-scan-report-v1")
        self.assertLessEqual(total, 2)
        self.assertEqual(total, len(items))
        for key in ("analyzed", "high", "medium", "unknown", "low", "unsupported_or_failed", "capped"):
            self.assertIn(key, summary)
        for item in items:
            self.assertIsInstance(item, dict)
            assert isinstance(item, dict)
            self.assertIsInstance(item.get("path"), str)
            self.assertIsInstance(item.get("status"), str)

    def test_report_command_writes_temporary_public_artifact(self) -> None:
        # Given: a bounded scan artifact in an isolated temporary directory.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan_path = root / "scan.json"
            report_path = root / "report.json"
            _write_low_signal_scan(scan_path)

            # When: the public report command packages that scan.
            completed = _run_cli("report", "--scan-json", str(scan_path), "--out", str(report_path))

            # Then: the command and parsed artifact prove report creation.
            self.assertEqual(completed.returncode, 0, completed.stderr)
            payload = object_value(json.loads(report_path.read_text(encoding="utf-8")))
            self.assertEqual(payload.get("version"), "deepfake-lens-scan-evidence-report-v1")
            self.assertTrue(str(payload.get("case_id", "")))
            self.assertIn(str(report_path), completed.stdout)

    def test_claim_policy_command_stays_bounded_to_candidate_review(self) -> None:
        # Given: one low-signal scan artifact and isolated output.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan_path = root / "scan.json"
            output_path = root / "claim-policy.json"
            _write_low_signal_scan(scan_path)

            # When: the public claim-policy command evaluates only that input.
            completed = _run_cli("claim-policy", "--scan-json", str(scan_path), "--out", str(output_path))

            # Then: the result is experimental review guidance, never a final verdict.
            self.assertEqual(completed.returncode, 0, completed.stderr)
            payload = object_value(json.loads(output_path.read_text(encoding="utf-8")))
            claim_strength = object_value(payload.get("claim_strength"))
            self.assertEqual(payload.get("version"), "deepfake-lens-claim-policy-v1")
            self.assertEqual(payload.get("claim_level"), "L1")
            self.assertEqual(payload.get("max_allowed_level"), "local_smoke")
            self.assertIn("missing_heldout_eval_artifact", string_list(claim_strength.get("blockers")))
            self.assertIn("legal proof of deepfake", string_list(claim_strength.get("forbidden_phrases")))

    def test_claim_policy_without_evidence_fails_clearly(self) -> None:
        # Given: a temporary output path but no evidence inputs.
        with tempfile.TemporaryDirectory() as tmp:
            output_path = Path(tmp) / "invalid.json"

            # When: the malformed public invocation is executed.
            completed = _run_cli("claim-policy", "--out", str(output_path))

            # Then: argparse reports a stable nonzero failure and writes nothing.
            self.assertEqual(completed.returncode, 2)
            self.assertIn("at least one evidence artifact is required", completed.stderr)
            self.assertFalse(output_path.exists())

if __name__ == "__main__":
    unittest.main()
