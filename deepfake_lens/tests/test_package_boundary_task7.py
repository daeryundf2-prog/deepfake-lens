from __future__ import annotations

import json
import importlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.json_types import object_rows


WRITER_NAMES = (
    "write_case_review_html",
    "write_case_review_jsonl",
    "write_eval_html_report",
    "write_heatmap_overlay_html",
    "write_html_report",
    "write_pdf_report",
)


class PackageBoundaryTask7CompatibilityTests(unittest.TestCase):
    def test_web_report_payload_owner_and_legacy_shim_share_identity(self) -> None:
        owner = importlib.import_module("deepfake_lens.reporting.web_payloads")
        legacy = importlib.import_module("deepfake_lens.webapp_reports")

        self.assertTrue(
            str(owner.__file__).endswith("deepfake_lens/reporting/web_payloads.py"),
            f"unexpected report payload owner: {owner.__file__}",
        )
        self.assertFalse(
            Path(__file__).resolve().parents[1].joinpath("reports").exists(),
            "deepfake_lens/reports/ must not shadow the public reports.py module",
        )
        for name in ("_result_payload", "_download_payload", "_heatmap_payload"):
            self.assertIs(getattr(legacy, name), getattr(owner, name))

    def test_public_reports_module_keeps_legacy_writer_api_when_t7_packages_exist(self) -> None:
        reports = importlib.import_module("deepfake_lens.reports")
        missing = [name for name in WRITER_NAMES if not hasattr(reports, name)]

        self.assertEqual(
            missing,
            [],
            f"deepfake_lens.reports resolved to {reports.__file__} without legacy writers",
        )

    def test_cli_help_imports_when_public_reports_module_is_available(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONPATH"] = str(repo_root)

        result = subprocess.run(
            [sys.executable, "-m", "deepfake_lens", "--help"],
            cwd=repo_root,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
            check=False,
        )

        self.assertEqual(
            result.returncode,
            0,
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}",
        )
        self.assertIn("usage:", result.stdout.lower())

    def test_security_check_follows_current_report_payload_owner(self) -> None:
        from deepfake_lens.security import build_security_check

        repo_root = Path(__file__).resolve().parents[2]
        payload = build_security_check(repo_root)
        checks = {str(check["name"]): bool(check["passed"]) for check in object_rows(payload["checks"])}

        self.assertTrue(checks["heatmap serving stays under requested root"], payload)
        self.assertTrue(payload["passed"], payload)

    def test_security_cli_reports_passed_true_after_package_boundary_move(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONPATH"] = str(repo_root)
        with tempfile.TemporaryDirectory() as tmp:
            output_path = Path(tmp) / "security.json"
            result = subprocess.run(
                [sys.executable, "-m", "deepfake_lens", "security", "--out", str(output_path)],
                cwd=repo_root,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=30,
                check=False,
            )
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(result.returncode, 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}")
        self.assertTrue(payload["passed"], payload)

    def test_runtime_dependency_guard_is_version_agnostic_but_rejects_extra_packages(self) -> None:
        from deepfake_lens.security import _runtime_dependencies_are_minimal

        with tempfile.TemporaryDirectory() as tmp:
            pyproject = Path(tmp) / "pyproject.toml"
            pyproject.write_text('[project]\ndependencies = ["Pillow>=99.0"]\n', encoding="utf-8")
            self.assertTrue(_runtime_dependencies_are_minimal(pyproject))

            pyproject.write_text(
                '[project]\ndependencies = ["Pillow>=99.0", "requests>=2"]\n',
                encoding="utf-8",
            )
            self.assertFalse(_runtime_dependencies_are_minimal(pyproject))

    def test_runtime_dependency_guard_accepts_valid_pep_508_version_specifiers(self) -> None:
        from deepfake_lens.security import _runtime_dependencies_are_minimal

        valid_requirements = (
            "Pillow",
            "Pillow>=99.0",
            "pillow~=11.0",
            "Pillow!=12.0.*",
            "Pillow==12.3.0",
            "Pillow<=12.3.0",
            "Pillow<13",
            "Pillow>0",
            "Pillow===12.3.0",
            "Pillow==12.3",
            "Pillow==12.3.*",
            "Pillow>=12.3.0.post1",
            "Pillow==12.3rc1",
            "Pillow~=12.3",
            "Pillow>=99.0,<100.0",
        )
        with tempfile.TemporaryDirectory() as tmp:
            pyproject = Path(tmp) / "pyproject.toml"
            for requirement in valid_requirements:
                with self.subTest(requirement=requirement):
                    pyproject.write_text(
                        f'[project]\ndependencies = ["{requirement}"]\n',
                        encoding="utf-8",
                    )
                    self.assertTrue(_runtime_dependencies_are_minimal(pyproject))

    def test_runtime_dependency_guard_rejects_malformed_extra_url_query_and_whitespace_requirements(self) -> None:
        from deepfake_lens.security import _runtime_dependencies_are_minimal

        invalid_requirements = (
            "Pillow???garbage",
            "Pillow[security]>=99.0",
            "Pillow @ https://example.invalid/Pillow.whl",
            "Pillow https://example.invalid/Pillow.whl",
            "Pillow>=99.0?garbage",
            "Pillow>=99.0://example.invalid/Pillow.whl",
            "Pillow >=99.0",
            "Pillow>=99.0, <100.0",
            "pİllow>=99.0",
            "Pillow>=*.0", "Pillow>=!1", "Pillow>=-1",
            "Pillow>=+1", "Pillow>=.1", "Pillow>=_1", "Pillow>=1,<*.0",
            "Pillow>=banana", "Pillow==1..2", "Pillow~=1", "Pillow>=1_*",
        )
        with tempfile.TemporaryDirectory() as tmp:
            pyproject = Path(tmp) / "pyproject.toml"
            for requirement in invalid_requirements:
                with self.subTest(requirement=requirement):
                    pyproject.write_text(
                        f'[project]\ndependencies = ["{requirement}"]\n',
                        encoding="utf-8",
                    )
                    self.assertFalse(_runtime_dependencies_are_minimal(pyproject))

    def test_runtime_dependency_guard_rejects_all_environment_markers(self) -> None:
        from deepfake_lens.security import _runtime_dependencies_are_minimal

        invalid_requirements = (
            "Pillow>=99.0; python_version >= '0'",
            "Pillow>=99.0; python_version < '0'",
            "Pillow>=99.0; python_version >> '3.0'",
            "Pillow>=99.0;",
        )
        with tempfile.TemporaryDirectory() as tmp:
            pyproject = Path(tmp) / "pyproject.toml"
            for requirement in invalid_requirements:
                with self.subTest(requirement=requirement):
                    pyproject.write_text(
                        f'[project]\ndependencies = ["{requirement}"]\n',
                        encoding="utf-8",
                    )
                    self.assertFalse(_runtime_dependencies_are_minimal(pyproject))

    def test_wheel_import_and_cli_help_without_packaging_or_pip(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory(prefix="pillow-isolated-wheel-") as tmp:
            temp_root = Path(tmp)
            source_copy = temp_root / "source"
            shutil.copytree(
                repo_root,
                source_copy,
                ignore=shutil.ignore_patterns(
                    ".git",
                    ".venv",
                    ".debug-journal.md",
                    ".omo",
                    "build",
                    "dist",
                    "*.egg-info",
                    "__pycache__",
                ),
            )
            wheelhouse = temp_root / "wheelhouse"
            build = subprocess.run(
                ["uv", "build", "--wheel", "--no-create-gitignore", "--out-dir", str(wheelhouse), str(source_copy)],
                cwd=source_copy,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=180,
                check=False,
            )
            self.assertEqual(
                build.returncode,
                0,
                f"wheel build stdout:\n{build.stdout}\nstderr:\n{build.stderr}",
            )
            wheels = tuple(wheelhouse.glob("*.whl"))
            self.assertEqual(len(wheels), 1, f"expected one wheel, found {wheels}")

            venv_path = temp_root / "venv"
            venv = subprocess.run(
                [sys.executable, "-m", "venv", "--without-pip", str(venv_path)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=60,
                check=False,
            )
            self.assertEqual(
                venv.returncode,
                0,
                f"venv stdout:\n{venv.stdout}\nstderr:\n{venv.stderr}",
            )
            venv_python = venv_path / "bin" / "python"
            install = subprocess.run(
                ["uv", "pip", "install", "--python", str(venv_python), str(wheels[0])],
                cwd=source_copy,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=180,
                check=False,
            )
            self.assertEqual(
                install.returncode,
                0,
                f"wheel install stdout:\n{install.stdout}\nstderr:\n{install.stderr}",
            )

            import_probe = subprocess.run(
                [
                    str(venv_python),
                    "-c",
                    "import importlib.util; assert importlib.util.find_spec('packaging') is None; assert importlib.util.find_spec('pip') is None; import deepfake_lens",
                ],
                cwd=temp_root,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=30,
                check=False,
            )
            self.assertEqual(
                import_probe.returncode,
                0,
                f"isolated import stdout:\n{import_probe.stdout}\nstderr:\n{import_probe.stderr}",
            )

            cli_probe = subprocess.run(
                [str(venv_python), "-m", "deepfake_lens", "--help"],
                cwd=temp_root,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=30,
                check=False,
            )
            self.assertEqual(
                cli_probe.returncode,
                0,
                f"isolated CLI stdout:\n{cli_probe.stdout}\nstderr:\n{cli_probe.stderr}",
            )
            self.assertIn("usage:", cli_probe.stdout.lower())


if __name__ == "__main__":
    unittest.main()
