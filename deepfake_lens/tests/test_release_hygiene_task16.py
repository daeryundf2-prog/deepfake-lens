from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import unittest
from fnmatch import fnmatch
from pathlib import Path

import scripts.quality_gate as quality_gate
import scripts.verify_deepfake_gap_closure_evidence as evidence_verifier
from deepfake_lens.json_types import object_value, string_list


REPO_ROOT = Path(__file__).resolve().parents[2]
VERIFY_SCRIPT = REPO_ROOT / "scripts" / "verify_deepfake_gap_closure_evidence.py"


def _workflow_patterns() -> list[str]:
    workflow = REPO_ROOT / ".github" / "workflows" / "deepfake-lens.yml"
    patterns: list[str] = []
    for raw_line in workflow.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line.startswith("- "):
            patterns.append(line[2:].strip().strip('"'))
    return patterns


def _is_covered(path: str, patterns: list[str]) -> bool:
    return any(fnmatch(path, pattern) for pattern in patterns)


class ReleaseHygieneTask16Test(unittest.TestCase):
    def test_ci_workflow_covers_standalone_deepfake_lens_paths(self) -> None:
        patterns = _workflow_patterns()
        required_paths = [
            "deepfake_lens/cli.py",
            "deepfake_lens/tests/test_core.py",
            "docs/deepfake-lens-cli.md",
            "experiments/train_detector.py",
            "fixtures/deepfake-lens-sample/README.md",
            "README.md",
            "pyproject.toml",
            "scripts/verify_deepfake_gap_closure_evidence.py",
            ".github/workflows/deepfake-lens.yml",
        ]

        uncovered = [path for path in required_paths if not _is_covered(path, patterns)]

        self.assertEqual(uncovered, [])

    def test_gap_closure_evidence_verifier_passes_and_blocks_missing_manual_qa(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = root / "plan.md"
            evidence = root / "evidence"
            pass_out = root / "pass.json"
            fail_out = root / "fail.json"
            plan.write_text(
                "\n".join(
                    [
                        "## TODOs",
                        "- [x] 1. First Task",
                        "- [x] 2. Second Task",
                    ]
                ),
                encoding="utf-8",
            )
            evidence.mkdir()
            for task in (1, 2):
                (evidence / f"task-{task}-red.txt").write_text("RED: expected failure\n", encoding="utf-8")
                (evidence / f"task-{task}-focused-tests.txt").write_text("OK\n", encoding="utf-8")
                (evidence / f"task-{task}-manual.tmux.txt").write_text("manual QA PASS\n", encoding="utf-8")
                (evidence / f"task-{task}-cleanup.txt").write_text("session_alive=false\n", encoding="utf-8")

            pass_result = subprocess.run(
                [
                    sys.executable,
                    str(VERIFY_SCRIPT),
                    "--plan",
                    str(plan),
                    "--evidence-root",
                    str(evidence),
                    "--tasks",
                    "2",
                    "--out",
                    str(pass_out),
                    "--md-out",
                    str(root / "pass.md"),
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(pass_result.returncode, 0, pass_result.stderr)
            self.assertEqual(json.loads(pass_out.read_text(encoding="utf-8"))["status"], "pass")

            (evidence / "task-2-manual.tmux.txt").unlink()
            fail_result = subprocess.run(
                [
                    sys.executable,
                    str(VERIFY_SCRIPT),
                    "--plan",
                    str(plan),
                    "--evidence-root",
                    str(evidence),
                    "--tasks",
                    "2",
                    "--out",
                    str(fail_out),
                    "--md-out",
                    str(root / "fail.md"),
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            payload = json.loads(fail_out.read_text(encoding="utf-8"))
            self.assertEqual(fail_result.returncode, 1)
            self.assertEqual(payload["status"], "fail")
            self.assertIn("manual_qa", payload["tasks"][1]["missing"])

    def test_deepfake_quality_gate_runs_full_discovery_by_default(self) -> None:
        commands: list[tuple[str, list[str]]] = []
        original_run_command = quality_gate.run_command

        def fake_run_command(label: str, command: list[str]) -> dict[str, object]:
            commands.append((label, command))
            return {"id": label, "command": command, "returncode": 0}

        try:
            quality_gate.run_command = fake_run_command
            args = argparse.Namespace(skip_tests=False, scope="deepfake", skip_deepfake_tests=False)
            quality_gate.run_tests(args)
        finally:
            quality_gate.run_command = original_run_command

        deepfake_commands = [command for label, command in commands if label == "deepfake_unit_tests"]
        self.assertEqual(deepfake_commands, [[sys.executable, "-m", "unittest", "discover", "deepfake_lens/tests"]])

    def test_ruff_check_falls_back_to_uv_when_python_module_is_unavailable(self) -> None:
        commands: list[tuple[str, list[str]]] = []
        original_run_command = quality_gate.run_command
        original_find_spec = quality_gate.importlib.util.find_spec

        def fake_find_spec(name: str) -> object:
            if name == "ruff":
                return None
            return original_find_spec(name)

        def fake_run_command(label: str, command: list[str]) -> dict[str, object]:
            commands.append((label, command))
            return {"id": label, "command": command, "returncode": 0}

        try:
            quality_gate.run_command = fake_run_command
            quality_gate.importlib.util.find_spec = fake_find_spec
            result = quality_gate.run_ruff("deepfake", require_ruff=True)
        finally:
            quality_gate.run_command = original_run_command
            quality_gate.importlib.util.find_spec = original_find_spec

        self.assertEqual(result["returncode"], 0)
        self.assertEqual(commands, [("ruff_check", ["uv", "run", "--extra", "dev", "ruff", "check", "deepfake_lens", "scripts"])])

    def test_metric_delta_report_blocks_missing_and_non_improved_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline = root / "baseline.json"
            same = root / "same.json"
            better = root / "better.json"
            baseline.write_text(json.dumps({"summary": {"sample_counts": {"image_best_samples": 4}}}), encoding="utf-8")
            same.write_text(json.dumps({"rows": [{"modality": "image", "samples": 4, "recall": 0.8}]}), encoding="utf-8")
            better.write_text(json.dumps({"rows": [{"modality": "image", "samples": 120, "recall": 0.81}]}), encoding="utf-8")

            blocked = evidence_verifier.build_metric_delta_report(baseline, [same])
            passed = evidence_verifier.build_metric_delta_report(baseline, [better])

        self.assertEqual(blocked["status"], "fail")
        self.assertIn("no_metric_improvement", string_list(blocked["blocker_codes"]))
        self.assertEqual(passed["status"], "pass")
        self.assertIn("sample_count", string_list(passed["improvement_kinds"]))

    def test_gap_closure_verifier_requires_metric_delta_files_when_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = root / "plan.md"
            evidence = root / "evidence"
            out = root / "out.json"
            plan.write_text("## TODOs\n- [x] 1. First Task\n", encoding="utf-8")
            evidence.mkdir()
            (evidence / "task-1-red.txt").write_text("RED\n", encoding="utf-8")
            (evidence / "task-1-focused-tests.txt").write_text("OK\n", encoding="utf-8")
            (evidence / "task-1-manual.tmux.txt").write_text("manual\n", encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    str(VERIFY_SCRIPT),
                    "--plan",
                    str(plan),
                    "--evidence-root",
                    str(evidence),
                    "--tasks",
                    "1",
                    "--out",
                    str(out),
                    "--md-out",
                    str(root / "out.md"),
                    "--require-metric-delta",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            payload = json.loads(out.read_text(encoding="utf-8"))

        self.assertEqual(result.returncode, 1)
        metric_delta = object_value(payload["metric_delta"])
        self.assertEqual(metric_delta["status"], "fail")
        self.assertIn("missing_metric_delta_inputs", string_list(metric_delta["blocker_codes"]))

    def test_gap_closure_verifier_supports_wave_plan_evidence_directories(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = root / "wave-plan.md"
            evidence = root / "evidence"
            out = root / "out.json"
            plan.write_text(
                "\n".join(
                    [
                        "## TODOs",
                        "- [x] W0 Baseline Authority.",
                        "- [x] W1 Evidence Schema.",
                    ]
                ),
                encoding="utf-8",
            )
            for wave in (0, 1):
                wave_root = evidence / f"wave-{wave}"
                wave_root.mkdir(parents=True)
                (wave_root / f"red-wave-{wave}.txt").write_text("RED\n", encoding="utf-8")
                (wave_root / f"green-wave-{wave}-tests.txt").write_text("OK\n", encoding="utf-8")
                (wave_root / f"manual-wave-{wave}.tmux.txt").write_text("manual\n", encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    str(VERIFY_SCRIPT),
                    "--plan",
                    str(plan),
                    "--evidence-root",
                    str(evidence),
                    "--tasks",
                    "2",
                    "--out",
                    str(out),
                    "--md-out",
                    str(root / "out.md"),
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            payload = json.loads(out.read_text(encoding="utf-8"))

        self.assertEqual(result.returncode, 0)
        self.assertEqual(payload["status"], "pass")
        self.assertEqual(object_value(payload["summary"])["passed"], 2)
        self.assertEqual([row["task"] for row in payload["tasks"]], [0, 1])

    def test_gap_closure_verifier_allows_wave_zero_baseline_exemption(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = root / "wave-plan.md"
            evidence = root / "evidence"
            out = root / "out.json"
            plan.write_text("## TODOs\n- [x] W0 Baseline Authority.\n", encoding="utf-8")
            wave_root = evidence / "wave-0"
            wave_root.mkdir(parents=True)
            (wave_root / "baseline-review.txt").write_text("baseline\n", encoding="utf-8")
            (wave_root / "green-baseline-tests.txt").write_text("OK\n", encoding="utf-8")
            (wave_root / "manual-baseline.tmux.txt").write_text("manual\n", encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    str(VERIFY_SCRIPT),
                    "--plan",
                    str(plan),
                    "--evidence-root",
                    str(evidence),
                    "--tasks",
                    "1",
                    "--out",
                    str(out),
                    "--md-out",
                    str(root / "out.md"),
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            payload = json.loads(out.read_text(encoding="utf-8"))
            tasks = payload["tasks"]
            if not isinstance(tasks, list):
                raise AssertionError("expected task rows")
            first_task = object_value(tasks[0])

        self.assertEqual(result.returncode, 0)
        self.assertEqual(payload["status"], "pass")
        self.assertIn("red-evidence-exemption", string_list(first_task["red_or_exemption_evidence"]))

    def test_standalone_runtime_surfaces_do_not_reference_removed_workspace_roots(self) -> None:
        checked_roots = [
            REPO_ROOT / ".github",
            REPO_ROOT / "deepfake_lens",
            REPO_ROOT / "scripts",
        ]
        forbidden_fragments = [
            ".omo/ulw-loop",
            ".omo/plans",
            "artifacts/commercial-grade",
            "artifacts/deepfake-accuracy/schema",
            "docs/forensics",
            "/Users/shinyoohag/Documents",
        ]
        offenders: list[str] = []

        for root in checked_roots:
            for path in sorted(root.rglob("*")):
                if not path.is_file() or "__pycache__" in path.parts or "tests" in path.parts:
                    continue
                text = path.read_text(encoding="utf-8", errors="ignore")
                for fragment in forbidden_fragments:
                    if fragment in text:
                        offenders.append(f"{path.relative_to(REPO_ROOT)} -> {fragment}")

        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
